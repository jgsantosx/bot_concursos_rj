from dataclasses import dataclass

from sqlalchemy import text

from config.settings import ESPERA_PRIMEIRA_LISTA
from src.banco import AGORA, hoje, transacao


@dataclass(frozen=True)
class Usuario:
    id: int
    chat_id: int
    admin: bool
    estados: tuple
    areas: tuple
    escolaridades: tuple
    salario_minimo: float
    recebe_alertas: bool
    configurado: bool
    resumo_diario: bool = False  # em vez de um alerta por concurso, um resumo por dia


_CAMPOS = """
    SELECT u.id, u.telegram_chat_id, u.admin, p.estados, p.areas_interesse, p.escolaridades,
           p.salario_minimo, p.ativo, p.filtros_desde IS NOT NULL, p.resumo_diario
    FROM usuarios u JOIN preferencias_usuario p ON p.usuario_id = u.id
"""


def _ler(conn, chat_id):
    linha = conn.execute(text(f"{_CAMPOS} WHERE u.telegram_chat_id = :chat"), {"chat": chat_id}).first()
    if linha is None:
        return None
    return Usuario(linha[0], linha[1], linha[2], tuple(linha[3]), tuple(linha[4]), tuple(linha[5]),
                   float(linha[6]), linha[7], linha[8], linha[9])


def obter(chat_id):
    with transacao() as conn:
        return _ler(conn, chat_id)


def registrar(user_id, chat_id, admin=False):
    """Cadastra no primeiro /start e reativa quem tinha bloqueado o bot. Guarda só os ids do Telegram."""
    with transacao() as conn:
        usuario_id = conn.execute(
            text(f"""
                INSERT INTO usuarios (telegram_user_id, telegram_chat_id, admin) VALUES (:user, :chat, :admin)
                ON CONFLICT (telegram_user_id) DO UPDATE
                SET telegram_chat_id = excluded.telegram_chat_id, admin = excluded.admin,
                    ativo = true, atualizado_em = {AGORA}
                RETURNING id
            """),
            {"user": user_id, "chat": chat_id, "admin": admin},
        ).scalar_one()
        conn.execute(
            text("INSERT INTO preferencias_usuario (usuario_id) VALUES (:id) ON CONFLICT DO NOTHING"), {"id": usuario_id})
        return _ler(conn, chat_id)


def gravar(usuario):
    """
    Guarda todas as escolhas da pessoa e recomeça a contagem de novidades: trocar um
    filtro não pode despejar de uma vez todas as vagas que já existiam.
    """
    with transacao() as conn:
        conn.execute(
            text(f"""
                UPDATE preferencias_usuario
                SET estados = CAST(:estados AS text[]), areas_interesse = CAST(:areas AS text[]),
                    escolaridades = CAST(:escolaridades AS text[]), salario_minimo = :salario, ativo = :ativo,
                    resumo_diario = :resumo,
                    atualizado_em = {AGORA},
                    filtros_desde = CASE WHEN filtros_desde IS NULL THEN NULL ELSE {AGORA} END
                WHERE usuario_id = :id
            """),
            {"id": usuario.id, "estados": list(usuario.estados), "areas": list(usuario.areas),
             "escolaridades": list(usuario.escolaridades), "salario": usuario.salario_minimo,
             "ativo": usuario.recebe_alertas, "resumo": usuario.resumo_diario})


def concluir_configuracao(chat_id):
    with transacao() as conn:
        conn.execute(
            text(f"""
                UPDATE preferencias_usuario p SET filtros_desde = {AGORA}
                FROM usuarios u
                WHERE u.id = p.usuario_id AND u.telegram_chat_id = :chat AND p.filtros_desde IS NULL
            """), {"chat": chat_id})
        return _ler(conn, chat_id)


def aguardando_primeira_leitura():
    """
    Quem terminou o cadastro e ainda não foi avisado do fim da leitura:
    [(usuario_id, chat_id, estados, já recebeu a primeira lista, já esperou bastante)].
    """
    with transacao() as conn:
        return [tuple(l) for l in conn.execute(text(f"""
            SELECT u.id, u.telegram_chat_id, p.estados, p.primeira_lista_em IS NOT NULL,
                   p.filtros_desde < {AGORA} - interval '{ESPERA_PRIMEIRA_LISTA} minutes'
            FROM usuarios u JOIN preferencias_usuario p ON p.usuario_id = u.id
            WHERE u.ativo AND p.ativo AND p.filtros_desde IS NOT NULL AND p.primeira_leitura_em IS NULL
        """))]


def _marcar(coluna, usuario_id):
    """True só para quem marcou primeiro: cada aviso sai uma vez."""
    with transacao() as conn:
        return conn.execute(
            text(f"UPDATE preferencias_usuario SET {coluna} = {AGORA} WHERE usuario_id = :id AND {coluna} IS NULL"),
            {"id": usuario_id}).rowcount == 1


def marcar_primeira_lista(usuario_id):
    return _marcar("primeira_lista_em", usuario_id)


def marcar_primeira_leitura(usuario_id):
    return _marcar("primeira_leitura_em", usuario_id)


def aguardando_resumo():
    """Quem prefere um resumo por dia e ainda não teve o de hoje: [(usuario_id, chat_id)]."""
    with transacao() as conn:
        return [tuple(l) for l in conn.execute(text("""
            SELECT u.id, u.telegram_chat_id FROM usuarios u JOIN preferencias_usuario p ON p.usuario_id = u.id
            WHERE u.ativo AND p.ativo AND p.resumo_diario AND p.filtros_desde IS NOT NULL
              AND p.resumo_em IS DISTINCT FROM :hoje
        """), {"hoje": hoje()})]


def marcar_resumo(usuario_id, dia):
    """Marca antes de enviar. False se outro envio já cuidou dele. dia=None desfaz, para tentar de novo."""
    with transacao() as conn:
        return conn.execute(
            text("""UPDATE preferencias_usuario SET resumo_em = CAST(:dia AS date)
                    WHERE usuario_id = :id AND resumo_em IS DISTINCT FROM CAST(:dia AS date)"""),
            {"id": usuario_id, "dia": dia}).rowcount == 1


def desativar(usuario_id):
    """A pessoa bloqueou o bot: para de tentar enviar até ela mandar /start de novo."""
    with transacao() as conn:
        conn.execute(text(f"UPDATE usuarios SET ativo = false, atualizado_em = {AGORA} WHERE id = :id"), {"id": usuario_id})


def excluir(chat_id):
    """Apaga a pessoa, as preferências, as vagas salvas e descartadas e o histórico de envios dela."""
    with transacao() as conn:
        conn.execute(text("DELETE FROM usuarios WHERE telegram_chat_id = :chat"), {"chat": chat_id})


def estados_em_uso():
    """Estados que alguém acompanha agora. Só eles são coletados."""
    with transacao() as conn:
        return set(conn.execute(text("""
            SELECT DISTINCT unnest(p.estados) FROM preferencias_usuario p JOIN usuarios u ON u.id = p.usuario_id
            WHERE u.ativo AND p.ativo AND p.filtros_desde IS NOT NULL
        """)).scalars())
