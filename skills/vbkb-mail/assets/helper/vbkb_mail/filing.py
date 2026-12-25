"""Copies a saved mail or one of its attachments into a folder the user names."""

import ntpath
import os
import shutil
from pathlib import Path

from . import mail_store
from .formats import MailError
from .settings import Settings


def file_mail(
    settings: Settings, mail_folder: Path, attachment: int | None, target: Path, name: str | None
) -> Path:
    """The new file in `target`. `attachment` counts from 1; `None` files the whole mail."""
    folder = Path(os.path.abspath(mail_folder))
    source = _source(settings, folder, attachment)
    if name is None:
        name = f"{folder.name}.eml" if attachment is None else source.name
    # Windows rules on every system: the target is often a shared drive.
    if name in ("", ".", "..") or ntpath.basename(name) != name or ntpath.isreserved(name):
        raise MailError("bad_file_name", name=name)
    if not target.is_absolute():
        raise MailError("path_not_absolute", folder=str(target))
    if not target.is_dir():
        raise MailError("target_folder_missing", folder=str(target))

    path = target / name
    _copy(source, path)
    _copy_mark(source, path)
    return path


def _source(settings: Settings, folder: Path, attachment: int | None) -> Path:
    not_a_mail = MailError("not_a_mail", folder=str(folder))
    try:
        inside = os.path.samefile(folder.parent, settings.mails)
    except (OSError, ValueError):
        inside = False
    if not inside or folder.is_symlink() or folder.is_junction():
        raise not_a_mail
    try:
        entries = mail_store.read_mail(folder)["attachments"]
    except MailError:
        raise not_a_mail from None

    if attachment is None:
        source = folder / "mail.eml"
        if not source.is_file():
            raise not_a_mail
        return source
    if 1 <= attachment <= len(entries) and "file" in entries[attachment - 1]:
        source = folder / "attachments" / entries[attachment - 1]["file"]
        if source.is_file():
            return source
    raise MailError("no_such_attachment", number=str(attachment))


def _copy(source: Path, path: Path) -> None:
    created = False
    try:
        with open(source, "rb") as original:
            # `x` fails if the name is taken, even if it was taken a moment ago.
            with open(path, "xb") as copy:
                created = True
                shutil.copyfileobj(original, copy)
            expected = os.fstat(original.fileno()).st_size
        if path.stat().st_size != expected:
            raise OSError(None, "size differs")
    except BaseException as error:
        if created:
            _remove(path)
        # Windows reports a folder of that name as a missing permission.
        elif isinstance(error, FileExistsError) or path.is_dir():
            raise MailError("target_exists", path=str(path)) from None
        if isinstance(error, OSError):
            reason = error.strerror or str(error)
            raise MailError("copy_incomplete", path=str(path), reason=reason) from error
        raise


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        # The network drive is gone, for example; the reason for the failed copy matters more.
        pass


def _copy_mark(source: Path, path: Path) -> None:
    """Keeps "from the internet", so Office opens the copy in protected view too."""
    if os.name == "nt":
        try:
            with open(f"{source}:Zone.Identifier", "rb") as original:
                mark = original.read()
            with open(f"{path}:Zone.Identifier", "wb") as copy:
                copy.write(mark)
        except OSError:
            # Not marked, or the target drive cannot store the mark.
            pass
