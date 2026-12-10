"""Single-process JSON store. No in-memory copy of customer job state is retained."""
import os
from pathlib import Path
import re
from threading import RLock
from time import time
from pydantic import ValidationError
from app.documents.pdf import DocumentError
from app.documents.state import PdfJob


class PdfJobStore:
    FILES = {'source.pdf', 'state.json', 'state.tmp', 'translated.pdf', 'translated_en.pdf', 'output.tmp'}

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.lock = RLock()

    def folder(self, job_id: str) -> Path:
        if not re.fullmatch(r'[0-9a-f]{32}', job_id):
            raise KeyError(job_id)
        folder = self.root / job_id
        if folder.exists() and (folder.is_symlink() or
                getattr(folder.lstat(), 'st_file_attributes', 0) & 0x400 or
                folder.resolve().parent != self.root):
            raise DocumentError('Unsafe job directory.')
        return folder

    def path(self, job_id: str, name: str) -> Path:
        if name not in self.FILES:
            raise DocumentError('Unknown job artifact.')
        folder = self.folder(job_id)
        path = folder / name
        if path.is_symlink() or (path.exists() and (path.resolve().parent != folder or
                getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)):
            raise DocumentError('Unsafe job artifact.')
        return path

    def ids(self) -> list[str]:
        return [p.name for p in self.root.iterdir() if re.fullmatch(r'[0-9a-f]{32}', p.name)
                and p.is_dir() and not p.is_symlink()
                and not (getattr(p.lstat(), 'st_file_attributes', 0) & 0x400)]

    def load(self, job_id: str) -> PdfJob:
        try:
            job = PdfJob.model_validate_json(self.path(job_id, 'state.json').read_text(encoding='utf-8'))
            if job.job_id != job_id:
                raise DocumentError('Job state identity mismatch.')
            return job
        except FileNotFoundError as exc:
            raise KeyError(job_id) from exc
        except (ValidationError, UnicodeError) as exc:
            raise DocumentError('Local job state cannot be read safely.') from exc

    def save(self, job: PdfJob) -> None:
        job.updated = time()
        temporary = self.path(job.job_id, 'state.tmp')
        try:
            with temporary.open('w', encoding='utf-8', newline='\n') as stream:
                stream.write(job.model_dump_json(indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path(job.job_id, 'state.json'))
        finally:
            temporary.unlink(missing_ok=True)

    def remove(self, job_id: str) -> None:
        folder = self.folder(job_id)
        if not folder.exists():
            return
        if any(p.name not in self.FILES for p in folder.iterdir()):
            raise DocumentError('Job directory contains unrecognized files; cleanup stopped.')
        for name in self.FILES:
            self.path(job_id, name).unlink(missing_ok=True)
        folder.rmdir()
