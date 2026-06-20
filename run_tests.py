"""Corre os testes e mostra o resumo com passed/fail."""
import subprocess
import sys
from pathlib import Path


def main():
    print("=" * 60)
    print("  CurtaStream — Suite de Testes")
    print("=" * 60)

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-v"],
        cwd=Path(__file__).parent,
        capture_output=True,
        text=True,
    )

    stdout = result.stdout
    stderr = result.stderr

    # Print the output line by line
    for line in stdout.splitlines():
        stripped = line.strip()
        if "PASSED" in stripped:
            print(f"  [PASS]  {stripped}")
        elif "FAILED" in stripped:
            print(f"  [FAIL]  {stripped}")
        elif "ERROR" in stripped:
            print(f"  [ERR ]  {stripped}")
        elif "passed" in stripped and "failed" in stripped:
            print()
            print("─" * 60)
            print(f"  {stripped}")
            print("─" * 60)
        elif "===" in stripped or "---" in stripped:
            continue
        else:
            print(f"     {stripped}")

    if stderr:
        for line in stderr.splitlines():
            if "warning" in line.lower() or "error" in line.lower():
                print(f"  [WARN]  {line.strip()}")

    failed_count = stdout.count("FAILED")
    passed_count = stdout.count("PASSED")
    total = passed_count + failed_count

    print()
    print("=" * 60)
    print(f"  Resumo: {total} testes | PASS={passed_count}  FAIL={failed_count}")
    print("=" * 60)

    return 1 if failed_count > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
