"""SMB 등 원격 스토리지 소스도 file_system 소스와 같은 결과로 추출한다 (SYN-8196).

원격 스토리지의 경로 객체(``SMBPath`` 등 UPath)는 ``os.PathLike`` 가 아니다.
fsspec memory 파일시스템의 UPath 가 같은 성질을 가져 원격 소스를 대신한다.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pymupdf
import pytest
from upath import UPath

from plugin.steps import ExtractPdfImagesStep


class Context:
    def __init__(self, organized_files: list[dict], pathlib_cwd) -> None:
        self.organized_files = organized_files
        self.pathlib_cwd = pathlib_cwd
        self.params: dict = {'extra_params': {'output_format': 'jpg', 'dpi': 72}}

    def log(self, event: str, data: dict, file: str | None = None) -> None:
        pass


@pytest.fixture(params=['file_system', 'remote'])
def source_root(request, tmp_path: Path):
    if request.param == 'file_system':
        return tmp_path / 'source'
    return UPath(f'memory:///syn-8196/{tmp_path.name}')


def _two_page_pdf() -> bytes:
    doc = pymupdf.open()
    for page_number in (1, 2):
        doc.new_page(width=100, height=80).insert_text((10, 40), f'page {page_number}')
    data = doc.tobytes()
    doc.close()
    return data


def test_pdf_source_renders_every_page_locally(source_root) -> None:
    source = source_root / 'image_1' / 'doc.pdf'
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(_two_page_pdf())
    context = Context([{'files': {'image_1': source}, 'meta': {}}], source_root)
    step = ExtractPdfImagesStep()

    assert not step.can_skip(context)
    result = step.execute(context)

    try:
        assert result.success, result.error
        pages = [entry['files']['image_1'] for entry in context.organized_files]
        # SYN-5331: '{원본파일명}_page_{index#}.파일포맷', 번호는 1부터 (SYN-8335)
        assert [p.name for p in pages] == ['doc_page_1.jpg', 'doc_page_2.jpg']
        assert all(isinstance(p, Path) and p.stat().st_size > 0 for p in pages)
        metas = [entry['meta'] for entry in context.organized_files]
        # SYN-5331 필수 메타 total_pages·page_number. page_count·page_index 는 기존 소비자를 위해 유지한다.
        assert [(m['total_pages'], m['page_number']) for m in metas] == [(2, 1), (2, 2)]
        assert [(m['page_count'], m['page_index']) for m in metas] == [(2, 1), (2, 2)]
        if not isinstance(source_root, os.PathLike):
            assert [p.name for p in source_root.rglob('*') if p.is_file()] == ['doc.pdf']
    finally:
        shutil.rmtree(context.params.get('temp_path', ''), ignore_errors=True)
