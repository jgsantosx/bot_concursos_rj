import glob
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

# Definidas antes de importar o projeto: o load_dotenv não troca variável que já existe,
# então os testes nunca usam as credenciais reais do .env.
os.environ.update({
    "TELEGRAM_TOKEN": "123:teste", "CHAT_ID": "42", "GEMINI_API_KEY": "teste", "GEMINI_MODEL": "",
    "DATABASE_URL": "postgresql://sem-banco-nos-testes/", "RENDER_EXTERNAL_URL": "", "ANALISES_POR_DIA": "",
})
sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

import pytest
from sqlalchemy import create_engine, text

from src import banco, sessao, varredura


@pytest.fixture(scope="session")
def servidor():
    """Usa TEST_DATABASE_URL ou sobe um Postgres temporário com os programas instalados na máquina."""
    if url := os.getenv("TEST_DATABASE_URL"):
        yield url
        return
    pastas = sorted(glob.glob("/usr/lib/postgresql/*/bin")) + [os.path.dirname(shutil.which("initdb") or "")]
    pasta = next((p for p in reversed(pastas) if p and os.path.exists(f"{p}/initdb")), None)
    if pasta is None:
        pytest.exit("Instale o PostgreSQL ou defina TEST_DATABASE_URL (veja o README).", returncode=2)
    base = tempfile.mkdtemp(prefix="pg")
    try:
        subprocess.run([f"{pasta}/initdb", "--no-sync", "-D", f"{base}/d", "-A", "trust", "-U", "teste"], check=True, capture_output=True)
        subprocess.run([f"{pasta}/pg_ctl", "-D", f"{base}/d", "-w", "-l", f"{base}/log", "-o",
                        f"-k {base} -c listen_addresses='' -c fsync=off", "start"], check=True, capture_output=True)
        yield f"postgresql://teste@/postgres?host={base}"
    finally:
        subprocess.run([f"{pasta}/pg_ctl", "-D", f"{base}/d", "-m", "immediate", "stop"], capture_output=True)
        shutil.rmtree(base, ignore_errors=True)


@pytest.fixture(scope="session")
def url_isolada(servidor):
    """Tudo acontece num schema só dos testes, apagado no final: o resto do banco não é tocado."""
    schema = f"teste_{uuid.uuid4().hex[:12]}"
    admin = create_engine(servidor)
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    yield f"{servidor}{'&' if '?' in servidor else '?'}options=-csearch_path%3D{schema}"
    with admin.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))


@pytest.fixture(autouse=True)
def ambiente(url_isolada, tmp_path, monkeypatch):
    """Cada teste começa com o banco vazio e sem esperas."""
    monkeypatch.setenv("DATABASE_URL", url_isolada)
    if banco._engine is None or not banco._tabelas_prontas:
        banco._engine, banco._tabelas_prontas = None, False
    with banco.transacao() as conn:
        conn.execute(text("TRUNCATE usuarios, oportunidades, coletas, trava_varredura CASCADE"))
    monkeypatch.setattr(varredura, "_ia_descansa_ate", varredura.datetime.min)
    monkeypatch.setattr(varredura, "fontes_com_erro", {})
    sessao._memoria.clear()
    sessao._por_gravar.clear()
    monkeypatch.setattr("src.notificador.ESPERA", 0)
    monkeypatch.setattr("src.inteligencia.ESPERA_COTA", 0)
    monkeypatch.setattr("src.inteligencia.ESPERA_ERRO", 0)
    monkeypatch.setattr("src.logger.FICHEIRO_LOG", str(tmp_path / "log.txt"))
