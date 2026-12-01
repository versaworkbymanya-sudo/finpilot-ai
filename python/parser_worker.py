"""Private subprocess entry point for untrusted invoice bytes."""
import json
import sys


def main():
    if sys.platform.startswith("linux"):
        import resource
        for limit, ceiling in [(resource.RLIMIT_AS, 1024**3), (resource.RLIMIT_CPU, 45),
                               (resource.RLIMIT_FSIZE, 8*1024**2)]:
            _, hard = resource.getrlimit(limit)
            value = min(ceiling, hard) if hard != resource.RLIM_INFINITY else ceiling
            resource.setrlimit(limit, (value, value))
    from documents import _parse_inputs
    data = sys.stdin.buffer.read(20*1024**2 + 1)
    if sys.argv[1] == "policy":
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass or len(pdf) > 60:
                raise ValueError("Unsupported policy PDF")
            rows = []
            total = 0
            for page in pdf:
                text = page.get_text()
                total += len(text)
                if total > 500_000:
                    raise ValueError("Policy text exceeds the limit")
                rows.append(text)
    else:
        rows = _parse_inputs(sys.argv[2], data)
    json.dump(rows, sys.stdout, allow_nan=False)


if __name__ == "__main__":
    main()
