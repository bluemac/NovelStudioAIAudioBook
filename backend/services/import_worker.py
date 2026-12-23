"""Disposable parser process for untrusted local PDF and EPUB imports."""
import json
import sys


def apply_resource_limits():
    # Windows has no resource module. The parent still enforces elapsed time.
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (20, 21))
        # RLIMIT_AS is unreliable for Python's large virtual address space on
        # macOS. Linux containers get an additional 1.5 GiB address-space cap.
        if sys.platform.startswith('linux'):
            resource.setrlimit(resource.RLIMIT_AS, (1_500_000_000, 1_500_000_000))
    except (ImportError, OSError, ValueError):
        pass


def main():
    from fastapi import HTTPException
    from .imports import parse_chapter
    suffix = sys.argv[1] if len(sys.argv) == 2 else ''
    if suffix not in ('.pdf', '.epub', 'epub_sections', 'pdf_sections'):
        return 2
    apply_resource_limits()
    content = sys.stdin.buffer.read(10_000_001)
    if len(content) > 10_000_000:
        return 2
    try:
        if suffix == 'epub_sections':
            from .epub_sections import extract_sections
            response = {'sections': extract_sections(content)}
        elif suffix == 'pdf_sections':
            from .pdf_sections import extract_sections
            response = {'sections': extract_sections(content)}
        else:
            chapter = parse_chapter('chapter' + suffix, 1, suffix, content)
            response = {'text': chapter.text}
    except HTTPException as exc:
        response = {'error': str(exc.detail)[:500]}
    except (ValueError, OSError) as exc:
        response = {'error': str(exc)[:500]}
    sys.stdout.write(json.dumps(response, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
