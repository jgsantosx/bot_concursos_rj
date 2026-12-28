import os
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

_engine = None
_tabelas_prontas = False
_trava = threading.Lock()

AGORA = "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')"  # as datas do banco ficam em UTC, sem fuso

# Só operações que somam: CREATE e ADD COLUMN "IF NOT EXISTS". Nada aqui apaga ou muda
# dados existentes, então rodar em um banco já em uso é seguro.
TABELAS = [
    f"""
    CREATE TABLE IF NOT EXISTS usuarios (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        telegram_user_id BIGINT NOT NULL UNIQUE CHECK (telegram_user_id > 0),
        telegram_chat_id BIGINT NOT NULL UNIQUE,
        ativo BOOLEAN NOT NULL DEFAULT true,
        admin BOOLEAN NOT NULL DEFAULT false,
        criado_em TIMESTAMP NOT NULL DEFAULT {AGORA},
        atualizado_em TIMESTAMP NOT NULL DEFAULT {AGORA}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS preferencias_usuario (
        usuario_id BIGINT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
        salario_minimo NUMERIC NOT NULL DEFAULT 0 CHECK (salario_minimo >= 0),
        areas_interesse TEXT[] NOT NULL DEFAULT '{{}}',
        ativo BOOLEAN NOT NULL DEFAULT true,
        criado_em TIMESTAMP NOT NULL DEFAULT {AGORA},
        atualizado_em TIMESTAMP NOT NULL DEFAULT {AGORA}
    )
    """,
    # filtros_desde: vazio enquanto a pessoa não terminou a configuração
    "ALTER TABLE preferencias_usuario ADD COLUMN IF NOT EXISTS estados TEXT[] NOT NULL DEFAULT '{}'",
    "ALTER TABLE preferencias_usuario ADD COLUMN IF NOT EXISTS filtros_desde TIMESTAMP",
    # primeira_leitura_em: quando avisamos que os concursos já abertos foram todos lidos
    "ALTER TABLE preferencias_usuario ADD COLUMN IF NOT EXISTS primeira_leitura_em TIMESTAMP",
    # primeira_lista_em: quando mostramos as primeiras vagas a quem acabou de chegar
    "ALTER TABLE preferencias_usuario ADD COLUMN IF NOT EXISTS primeira_lista_em TIMESTAMP",
    "ALTER TABLE preferencias_usuario ADD COLUMN IF NOT EXISTS escolaridades TEXT[] NOT NULL DEFAULT '{}'",
    # resumo_em: o último dia em que o resumo diário foi montado
    "ALTER TABLE preferencias_usuario ADD COLUMN IF NOT EXISTS resumo_diario BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE preferencias_usuario ADD COLUMN IF NOT EXISTS resumo_em DATE",
    f"""
    CREATE TABLE IF NOT EXISTS oportunidades (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        canonical_key TEXT NOT NULL UNIQUE,
        titulo TEXT NOT NULL,
        orgao TEXT,
        url TEXT NOT NULL,
        data_publicacao DATE,
        data_inscricao_inicio DATE,
        data_inscricao_fim DATE,
        data_prova DATE,
        status TEXT NOT NULL DEFAULT 'ativo' CHECK (status IN ('ativo', 'expirado')),
        criado_em TIMESTAMP NOT NULL DEFAULT {AGORA},
        atualizado_em TIMESTAMP NOT NULL DEFAULT {AGORA}
    )
    """,
    # novidade: apareceu depois da primeira leitura da página (só essas viram alerta automático)
    """
    ALTER TABLE oportunidades
        ADD COLUMN IF NOT EXISTS origem TEXT,
        ADD COLUMN IF NOT EXISTS estados TEXT[] NOT NULL DEFAULT '{}',
        ADD COLUMN IF NOT EXISTS areas TEXT[] NOT NULL DEFAULT '{}',
        ADD COLUMN IF NOT EXISTS salario_maximo NUMERIC,
        ADD COLUMN IF NOT EXISTS vagas INTEGER,
        ADD COLUMN IF NOT EXISTS cargo TEXT,
        ADD COLUMN IF NOT EXISTS nivel TEXT,
        ADD COLUMN IF NOT EXISTS novidade BOOLEAN NOT NULL DEFAULT false,
        ADD COLUMN IF NOT EXISTS tentativas_analise INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS analisar_apos TIMESTAMP
    """,
    # outras_areas: as que passam das principais em concursos com cargos de muitas áreas
    "ALTER TABLE oportunidades ADD COLUMN IF NOT EXISTS outras_areas TEXT[] NOT NULL DEFAULT '{}'",
    # escolaridades: o próprio banco calcula a partir de "nivel", inclusive nas vagas antigas
    """
    ALTER TABLE oportunidades ADD COLUMN IF NOT EXISTS escolaridades TEXT[] GENERATED ALWAYS AS (
        array_remove(ARRAY[
            CASE WHEN nivel ~* 'fundamental|alfabetizad' THEN 'fundamental' END,
            CASE WHEN nivel ~* 'médio|medio|magistério|magisterio' THEN 'medio' END,
            CASE WHEN nivel ~* 'técnico|tecnico' THEN 'tecnico' END,
            CASE WHEN nivel ~* 'superior' THEN 'superior' END
        ], NULL)) STORED
    """,
    f"""
    CREATE TABLE IF NOT EXISTS analises (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        oportunidade_id BIGINT NOT NULL UNIQUE REFERENCES oportunidades(id) ON DELETE CASCADE,
        modelo TEXT NOT NULL CHECK (modelo <> ''),
        prompt_version INTEGER NOT NULL,
        schema_version INTEGER NOT NULL,
        content_hash TEXT NOT NULL CHECK (content_hash ~ '^[0-9a-f]{{64}}$'),
        dados_json JSONB NOT NULL CHECK (jsonb_typeof(dados_json) = 'object'),
        criado_em TIMESTAMP NOT NULL DEFAULT {AGORA},
        atualizado_em TIMESTAMP NOT NULL DEFAULT {AGORA},
        CHECK (prompt_version > 0 AND schema_version > 0)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS entregas (
        usuario_id BIGINT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        oportunidade_id BIGINT NOT NULL REFERENCES oportunidades(id) ON DELETE CASCADE,
        status TEXT NOT NULL CHECK (status IN ('enviando', 'enviado', 'falhou')),
        tentativas INTEGER NOT NULL DEFAULT 1,
        atualizado_em TIMESTAMP NOT NULL DEFAULT {AGORA},
        PRIMARY KEY (usuario_id, oportunidade_id)
    )
    """,
    # lembrada_para: o prazo que já foi lembrado. Se a inscrição for prorrogada, lembra de novo
    """
    CREATE TABLE IF NOT EXISTS salvas (
        usuario_id BIGINT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        oportunidade_id BIGINT NOT NULL REFERENCES oportunidades(id) ON DELETE CASCADE,
        salva_em DATE NOT NULL,
        lembrada_para DATE,
        PRIMARY KEY (usuario_id, oportunidade_id)
    )
    """,
    # descartadas: as que a pessoa marcou como "não me interessa"
    """
    CREATE TABLE IF NOT EXISTS descartadas (
        usuario_id BIGINT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        oportunidade_id BIGINT NOT NULL REFERENCES oportunidades(id) ON DELETE CASCADE,
        PRIMARY KEY (usuario_id, oportunidade_id)
    )
    """,
    "CREATE TABLE IF NOT EXISTS coletas (origem TEXT PRIMARY KEY, ultima TIMESTAMP NOT NULL)",
    "CREATE TABLE IF NOT EXISTS trava_varredura (nome TEXT PRIMARY KEY, dono TEXT NOT NULL, expira_em TIMESTAMP NOT NULL)",
    "CREATE INDEX IF NOT EXISTS oportunidades_estados_idx ON oportunidades USING gin (estados)",
]


def agora():
    """Data e hora no Brasil (o servidor do Render roda em UTC)."""
    return datetime.now(ZoneInfo("America/Sao_Paulo"))


def hoje():
    return agora().date()


def _obter_engine():
    """Uma única engine por processo. O pre_ping cobre o Neon, que derruba conexões ociosas."""
    global _engine
    if _engine is None:
        url = os.getenv("DATABASE_URL")
        if not url:
            raise RuntimeError("DATABASE_URL não configurada")
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        _engine = create_engine(url, pool_pre_ping=True)
    return _engine


def transacao():
    """
    Abre uma transação (commit ao sair, rollback em erro) com as tabelas garantidas.
    Erros de banco sobem para quem chamou decidir o que fazer.
    """
    global _tabelas_prontas
    with _trava:
        engine = _obter_engine()
        if not _tabelas_prontas:
            with engine.begin() as conn:
                for sql in TABELAS:
                    conn.execute(text(sql))
            _tabelas_prontas = True
    return engine.begin()


def inicializar_banco():
    """Testa a conexão na partida. Se falhar, o bot sobe e tenta de novo no próximo uso."""
    try:
        with transacao() as conn:
            conn.execute(text("SELECT 1"))
        print("✅ Banco de Dados conectado e tabelas verificadas.")
        return True
    except Exception as e:
        print(f"⚠️ Falha ao inicializar o Banco: {e}")
        return False


def pegar_trava(nome, dono, minutos=10):
    """
    Impede que duas cópias do bot façam o mesmo trabalho (acontece por instantes em cada
    deploy). A trava vence sozinha se quem a pegou cair.
    """
    with transacao() as conn:
        return conn.execute(
            text(f"""
                INSERT INTO trava_varredura (nome, dono, expira_em)
                VALUES (:nome, :dono, {AGORA} + make_interval(mins => :minutos))
                ON CONFLICT (nome) DO UPDATE SET dono = excluded.dono, expira_em = excluded.expira_em
                WHERE trava_varredura.dono = excluded.dono OR trava_varredura.expira_em < {AGORA}
                RETURNING 1
            """),
            {"nome": nome, "dono": dono, "minutos": minutos},
        ).first() is not None


def soltar_trava(nome, dono):
    """Libera assim que o trabalho termina, para a próxima cópia do bot não esperar o vencimento."""
    with transacao() as conn:
        conn.execute(text("DELETE FROM trava_varredura WHERE nome = :nome AND dono = :dono"), {"nome": nome, "dono": dono})
