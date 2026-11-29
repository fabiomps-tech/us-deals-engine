"""Publica site/ no GitHub Pages: commita site/ (+ dados) e faz git push.

O workflow .github/workflows/update_deals.yml detecta o push em site/** e publica no Pages.
"""
import shutil
import subprocess

from config import BASE_DIR, SITE_DIR


def _git(*args, check=True):
    print("[deploy] $ git", " ".join(args))
    return subprocess.run(["git", *args], cwd=BASE_DIR, check=check, text=True, capture_output=not check)


def deploy():
    if not (SITE_DIR / "index.html").exists():
        raise RuntimeError("site/index.html não existe; rode --build antes")
    if not shutil.which("git") or not (BASE_DIR / ".git").exists():
        raise RuntimeError("Repositório git não encontrado (clone fabiomps-tech/us-deals-engine)")
    if not _git("remote", check=False).stdout.strip():
        raise RuntimeError("Nenhum remoto git configurado")
    _git("add", "-f", "site", "data/deals.db", "queue/shorts_queue.json", check=False)
    r = _git("commit", "-m", "chore: update deals site", check=False)
    if r.returncode != 0 and "nothing to commit" not in (r.stdout + r.stderr):
        raise RuntimeError(f"git commit falhou: {r.stderr.strip()}")
    _git("push", "origin", "HEAD:main")
    print("[deploy] push feito; o GitHub Actions publica site/ no Pages")


if __name__ == "__main__":
    deploy()
