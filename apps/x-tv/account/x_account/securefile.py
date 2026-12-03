"""Fichiers privés du compte X : hors dépôt Git, propriétaire = processus, aucun accès groupe/autres.

Pas de chiffrement maison : la stdlib n'offre pas d'AES et une clé posée sur le même disque ne protège pas contre le
même utilisateur. La protection est l'isolement (répertoire 0700, fichiers 0600, O_NOFOLLOW, hors dépôt), cf. README.
"""
from __future__ import annotations

import os
import pathlib
import secrets
import stat

_RFLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
_WFLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


class InsecurePath(Exception):
    """Emplacement refusé (dans un dépôt, permissions trop larges, lien symbolique, mauvais propriétaire)."""


def git_root(path: pathlib.Path):
    """Premier ancêtre (inclus) contenant `.git` (dossier ou fichier de worktree), sinon None."""
    p = pathlib.Path(path).resolve()
    for cand in (p, *p.parents):
        if os.path.lexists(cand / ".git"):
            return cand
    return None


def require_outside_repo(path) -> pathlib.Path:
    p = pathlib.Path(path)
    if not p.is_absolute():
        raise InsecurePath("chemin absolu exigé")
    root = git_root(p)
    if root is not None:
        raise InsecurePath("emplacement dans un dépôt Git refusé")
    return p.resolve()


def check_private_dir(path) -> pathlib.Path:
    p = require_outside_repo(path)
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        raise InsecurePath("répertoire d'état absent") from None
    if not stat.S_ISDIR(st.st_mode):
        raise InsecurePath("répertoire d'état : pas un répertoire (ou lien symbolique)")
    if st.st_uid != os.getuid():
        raise InsecurePath("répertoire d'état : autre propriétaire")
    if st.st_mode & 0o077:
        raise InsecurePath("répertoire d'état : accès groupe/autres refusé (0700 exigé)")
    return p


def read_private(path, max_bytes: int) -> bytes:
    """Lit un fichier régulier 0600 (ou plus strict) du processus. FileNotFoundError si absent."""
    fd = os.open(path, _RFLAGS)  # ELOOP si lien symbolique
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise InsecurePath("pas un fichier régulier")
        if st.st_uid != os.getuid():
            raise InsecurePath("fichier : autre propriétaire")
        if st.st_mode & 0o077:
            raise InsecurePath("fichier : accès groupe/autres refusé (0600 exigé)")
        if st.st_size > max_bytes:
            raise InsecurePath("fichier trop grand")
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(max_bytes + 1)
    finally:
        os.close(fd)
    if len(data) > max_bytes:
        raise InsecurePath("fichier trop grand")
    return data


def read_private_path(path, max_bytes: int) -> bytes:
    """Fichier fourni par le propriétaire (secret client, clé TLS, configuration) : hors dépôt + 0600."""
    p = require_outside_repo(path)
    try:
        return read_private(p, max_bytes)
    except OSError as e:
        raise InsecurePath(f"fichier illisible ({type(e).__name__})") from None


def write_private_atomic(directory: pathlib.Path, name: str, data: bytes) -> None:
    """Écriture atomique 0600 : fichier temporaire O_EXCL|O_NOFOLLOW, fsync, rename, fsync du répertoire."""
    if "/" in name or name.startswith("."):
        raise ValueError("nom de fichier invalide")
    tmp = directory / f".{name}.{secrets.token_hex(8)}.tmp"
    fd = os.open(tmp, _WFLAGS, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)
            view = memoryview(data)
            while view:
                n = os.write(fd, view)
                view = view[n:]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, directory / name)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    dfd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def remove_private(directory: pathlib.Path, name: str) -> None:
    try:
        os.unlink(directory / name)
    except FileNotFoundError:
        pass
