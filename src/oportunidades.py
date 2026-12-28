import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from sqlalchemy import text

from config.settings import DIAS_LEMBRETE, ESTADOS, MAX_TENTATIVAS_ENTREGA, VAGAS_POR_PAGINA, VERSAO_ESQUEMA, VERSAO_PROMPT
from src.banco import AGORA, hoje, transacao


@dataclass(frozen=True)
class Oportunidade:
    id: int
    titulo: str
    orgao: str
    url: str
    estados: tuple
    areas: tuple
    outras_areas: tuple
    salario_maximo: float
    vagas: int
    cargo: str
    nivel: str
    fim: date
    dados: dict             # resultado da análise; vazio enquanto ela não aconteceu
    salva: bool = False
    principal: bool = True  # False: só combina pelas outras áreas de um concurso grande
    descartada: bool = False


@dataclass(frozen=True)
class Pagina:
    vagas: list
    inicio: int
    total: int
    em_analise: int = 0


_CAMPOS = """o.id, o.titulo, o.orgao, o.url, o.estados, o.areas, o.outras_areas, o.salario_maximo, o.vagas, o.cargo,
             o.nivel, o.data_inscricao_fim"""

# Inscrição encerrada nunca aparece, mesmo que a página ainda não tenha sido lida de novo hoje
_ABERTA = "o.status = 'ativo' AND (o.data_inscricao_fim IS NULL OR o.data_inscricao_fim >= :hoje)"

# Na dúvida (salário, área ou escolaridade não identificados) a vaga passa: melhor conferir do que perder
_COMBINA = """
    o.estados && p.estados
    AND (p.areas_interesse = '{}' OR o.areas = '{}' OR (o.areas || o.outras_areas) && p.areas_interesse)
    AND (p.escolaridades = '{}' OR o.escolaridades = '{}' OR o.escolaridades && p.escolaridades)
    AND (o.salario_maximo IS NULL OR o.salario_maximo = 0 OR o.salario_maximo >= p.salario_minimo)
    AND NOT EXISTS (SELECT 1 FROM descartadas d WHERE d.usuario_id = p.usuario_id AND d.oportunidade_id = o.id)
"""
_AREA_PRINCIPAL = "(p.areas_interesse = '{}' OR o.areas = '{}' OR o.areas && p.areas_interesse)"

# O que a pessoa (:u) fez com a vaga
_MARCAS = """
    EXISTS (SELECT 1 FROM salvas s WHERE s.usuario_id = :u AND s.oportunidade_id = o.id) AS salva,
    EXISTS (SELECT 1 FROM descartadas d WHERE d.usuario_id = :u AND d.oportunidade_id = o.id) AS descartada
"""

_ANALISADA = f"a.oportunidade_id = o.id AND a.schema_version = {VERSAO_ESQUEMA}"

# Uma salva que depois foi descartada fica escondida, mas volta inteira se a pessoa desfizer
_NAO_DESCARTADA = """
    NOT EXISTS (SELECT 1 FROM descartadas d WHERE d.usuario_id = s.usuario_id AND d.oportunidade_id = s.oportunidade_id)
"""

# Uma entrega presa em 'enviando' (o bot caiu no meio) volta a valer depois de 10 minutos
_REENVIAVEL = f"""
    e.tentativas < {MAX_TENTATIVAS_ENTREGA}
    AND (e.status = 'falhou' OR (e.status = 'enviando' AND e.atualizado_em < {AGORA} - interval '10 minutes'))
"""
_NAO_ENTREGUE = f"""
    NOT EXISTS (SELECT 1 FROM entregas e
                WHERE e.usuario_id = p.usuario_id AND e.oportunidade_id = o.id AND NOT ({_REENVIAVEL}))
"""


def _montar(linha):
    return Oportunidade(
        linha.id, linha.titulo, linha.orgao or linha.titulo, linha.url, tuple(linha.estados), tuple(linha.areas),
        tuple(linha.outras_areas), float(linha.salario_maximo or 0), linha.vagas, linha.cargo, linha.nivel,
        linha.data_inscricao_fim, getattr(linha, "dados_json", None) or {},
        getattr(linha, "salva", False), getattr(linha, "principal", True), getattr(linha, "descartada", False))


# --- COLETA ---
def origens_em_dia(horas):
    """Páginas lidas com sucesso nas últimas horas."""
    with transacao() as conn:
        return set(conn.execute(
            text(f"SELECT origem FROM coletas WHERE ultima > {AGORA} - make_interval(hours => :horas)"),
            {"horas": horas}).scalars())


def orgaos_abertos(uf, prefixo):
    """(órgão, vagas) dos concursos abertos de uma fonte no estado, para achar repetidos em outra."""
    with transacao() as conn:
        return [tuple(l) for l in conn.execute(
            text("SELECT orgao, vagas FROM oportunidades WHERE status = 'ativo' AND :uf = ANY(estados) AND origem LIKE :p"),
            {"uf": uf, "p": f"{prefixo}%"})]


def salvar_coleta(origem, itens):
    """
    Grava o que a página mostra agora e encerra o que saiu dela. Só conta como novidade o
    que apareceu numa página que já vinha sendo lida: a primeira leitura é o estoque.
    """
    unicos = {item["chave"]: item for item in itens}
    with transacao() as conn:
        acompanhada = conn.execute(
            text(f"SELECT 1 FROM coletas WHERE origem = :o AND ultima > {AGORA} - interval '1 day'"),
            {"o": origem}).first() is not None
        novas = conn.execute(
            text(f"""
                INSERT INTO oportunidades AS o
                    (canonical_key, titulo, orgao, url, data_inscricao_fim, estados, areas, salario_maximo,
                     vagas, cargo, nivel, origem, novidade, status)
                SELECT x.chave, x.titulo, x.orgao, x.url, x.fim, x.estados, x.areas, x.salario_maximo,
                       x.vagas, x.cargo, x.nivel, :origem, :novidade,
                       CASE WHEN x.fim < :hoje THEN 'expirado' ELSE 'ativo' END
                FROM jsonb_to_recordset(CAST(:itens AS jsonb)) AS x(
                    chave text, titulo text, orgao text, url text, fim date, estados text[], areas text[],
                    salario_maximo numeric, vagas integer, cargo text, nivel text)
                ON CONFLICT (canonical_key) DO UPDATE SET
                    titulo = excluded.titulo, orgao = excluded.orgao, url = excluded.url, origem = excluded.origem,
                    estados = excluded.estados, cargo = excluded.cargo,
                    nivel = COALESCE(excluded.nivel, o.nivel), vagas = excluded.vagas,
                    areas = CASE WHEN o.areas = '{{}}' THEN excluded.areas ELSE o.areas END,
                    salario_maximo = GREATEST(o.salario_maximo, excluded.salario_maximo),
                    data_inscricao_fim = COALESCE(excluded.data_inscricao_fim, o.data_inscricao_fim),
                    status = CASE WHEN COALESCE(excluded.data_inscricao_fim, o.data_inscricao_fim) < :hoje
                                  THEN 'expirado' ELSE 'ativo' END,
                    atualizado_em = {AGORA}
                RETURNING (xmax = 0)
            """),
            {"itens": json.dumps(list(unicos.values()), default=str), "origem": origem,
             "novidade": acompanhada, "hoje": hoje()},
        ).scalars().all()
        conn.execute(
            text(f"""
                UPDATE oportunidades SET status = 'expirado', atualizado_em = {AGORA}
                WHERE origem = :origem AND status = 'ativo' AND canonical_key <> ALL(CAST(:chaves AS text[]))
            """), {"origem": origem, "chaves": list(unicos)})
        conn.execute(
            text(f"""
                INSERT INTO coletas (origem, ultima) VALUES (:o, {AGORA})
                ON CONFLICT (origem) DO UPDATE SET ultima = excluded.ultima
            """), {"o": origem})
    return sum(novas)


def encerrar_vencidas():
    with transacao() as conn:
        return conn.execute(
            text(f"""UPDATE oportunidades SET status = 'expirado', atualizado_em = {AGORA}
                     WHERE status = 'ativo' AND data_inscricao_fim < :hoje"""), {"hoje": hoje()}).rowcount


# --- ANÁLISE ---
def proxima_para_analisar():
    """A próxima vaga aberta, ainda sem análise, que combine com alguém ou que alguém tenha salvado."""
    with transacao() as conn:
        linha = conn.execute(
            text(f"""
                SELECT {_CAMPOS} FROM oportunidades o
                WHERE {_ABERTA}
                  AND (o.analisar_apos IS NULL OR o.analisar_apos <= {AGORA})
                  AND NOT EXISTS (SELECT 1 FROM analises a WHERE {_ANALISADA})
                  AND (EXISTS (SELECT 1 FROM preferencias_usuario p JOIN usuarios u ON u.id = p.usuario_id
                               WHERE u.ativo AND p.ativo AND p.filtros_desde IS NOT NULL AND {_COMBINA})
                       OR EXISTS (SELECT 1 FROM salvas s WHERE s.oportunidade_id = o.id))
                ORDER BY o.novidade DESC, o.tentativas_analise, o.data_inscricao_fim NULLS LAST, o.id
                LIMIT 1
            """), {"hoje": hoje()}).first()
    return _montar(linha) if linha else None


def analises_hoje():
    with transacao() as conn:
        return conn.execute(text(f"""
            SELECT count(*) FROM analises WHERE atualizado_em >= date_trunc('day', {AGORA})
        """)).scalar_one()


def salvar_analise(oportunidade_id, dados, texto, modelo):
    """Guarda a análise e completa a vaga. O prazo da lista do site vale mais que o lido pela IA."""
    with transacao() as conn:
        conn.execute(
            text(f"""
                INSERT INTO analises (oportunidade_id, modelo, prompt_version, schema_version, content_hash, dados_json)
                VALUES (:id, :modelo, :prompt, :esquema, :hash, CAST(:dados AS jsonb))
                ON CONFLICT (oportunidade_id) DO UPDATE SET
                    modelo = excluded.modelo, prompt_version = excluded.prompt_version,
                    schema_version = excluded.schema_version, content_hash = excluded.content_hash,
                    dados_json = excluded.dados_json, atualizado_em = {AGORA}
            """),
            {"id": oportunidade_id, "modelo": modelo, "prompt": VERSAO_PROMPT, "esquema": VERSAO_ESQUEMA,
             "hash": hashlib.sha256(texto.encode()).hexdigest(),
             "dados": json.dumps(dados, default=str, ensure_ascii=False)})
        conn.execute(
            text(f"""
                UPDATE oportunidades SET
                    areas = CASE WHEN CAST(:areas AS text[]) = '{{}}' THEN areas ELSE CAST(:areas AS text[]) END,
                    outras_areas = CAST(:outras AS text[]),
                    nivel = COALESCE(nivel, CAST(:nivel AS text)),
                    salario_maximo = GREATEST(salario_maximo, CAST(:salario AS numeric)),
                    data_inscricao_inicio = COALESCE(CAST(:inicio AS date), data_inscricao_inicio),
                    data_inscricao_fim = COALESCE(data_inscricao_fim, CAST(:fim AS date)),
                    data_prova = COALESCE(CAST(:prova AS date), data_prova),
                    status = CASE WHEN COALESCE(data_inscricao_fim, CAST(:fim AS date)) < :hoje
                                  THEN 'expirado' ELSE status END,
                    atualizado_em = {AGORA}
                WHERE id = :id
            """),
            {"id": oportunidade_id, "areas": dados["areas"], "outras": dados["outras_areas"], "nivel": dados["nivel"],
             "salario": dados["salario_valor"] or None,
             "inicio": dados["inicio_inscricao"], "fim": dados["fim_inscricao"], "prova": dados["data_prova"],
             "hoje": hoje()})


def registrar_falha_analise(oportunidade_id):
    """Soma uma falha e adia a próxima tentativa (1h, 2h...). Devolve o total de falhas."""
    with transacao() as conn:
        return conn.execute(
            text(f"""
                UPDATE oportunidades SET tentativas_analise = tentativas_analise + 1,
                    analisar_apos = {AGORA} + make_interval(hours => tentativas_analise + 1)
                WHERE id = :id RETURNING tentativas_analise
            """), {"id": oportunidade_id}).scalar_one()


# --- LISTAS ---
def listar(usuario_id, inicio=0):
    """Uma página das vagas abertas da pessoa: primeiro as da área dela, pelo prazo mais próximo."""
    with transacao() as conn:
        linhas = conn.execute(
            text(f"""
                SELECT {_CAMPOS}, a.dados_json, a.id IS NOT NULL AS pronta, {_AREA_PRINCIPAL} AS principal,
                       {_MARCAS},
                       count(*) FILTER (WHERE a.id IS NOT NULL) OVER () AS total,
                       count(*) FILTER (WHERE a.id IS NULL) OVER () AS em_analise
                FROM preferencias_usuario p, oportunidades o LEFT JOIN analises a ON {_ANALISADA}
                WHERE p.usuario_id = :u AND {_ABERTA} AND {_COMBINA}
                ORDER BY pronta DESC, principal DESC, o.data_inscricao_fim NULLS LAST, o.id
                OFFSET :inicio LIMIT :limite
            """), {"u": usuario_id, "hoje": hoje(), "inicio": inicio, "limite": VAGAS_POR_PAGINA}).all()
    prontas = [_montar(l) for l in linhas if l.pronta]
    if inicio and not prontas:  # a lista encolheu desde que a página foi aberta
        return listar(usuario_id)
    return Pagina(prontas, inicio, linhas[0].total, linhas[0].em_analise) if linhas else Pagina([], 0, 0)


def listar_salvas(usuario_id, inicio=0):
    """As vagas que a pessoa salvou e continuam abertas, mesmo que ela tenha mudado os filtros."""
    with transacao() as conn:
        linhas = conn.execute(
            text(f"""
                SELECT {_CAMPOS}, a.dados_json, true AS salva, count(*) OVER () AS total
                FROM salvas s JOIN oportunidades o ON o.id = s.oportunidade_id
                     LEFT JOIN analises a ON a.oportunidade_id = o.id
                WHERE s.usuario_id = :u AND {_ABERTA} AND {_NAO_DESCARTADA}
                ORDER BY o.data_inscricao_fim NULLS LAST, o.id OFFSET :inicio LIMIT :limite
            """), {"u": usuario_id, "hoje": hoje(), "inicio": inicio, "limite": VAGAS_POR_PAGINA}).all()
    if inicio and not linhas:
        return listar_salvas(usuario_id)
    return Pagina([_montar(l) for l in linhas], inicio, linhas[0].total) if linhas else Pagina([], 0, 0)


def abrir(usuario_id, oportunidade_id):
    """Uma vaga da lista, ou None se a inscrição já encerrou."""
    with transacao() as conn:
        linha = conn.execute(
            text(f"""
                SELECT {_CAMPOS}, a.dados_json, {_MARCAS}
                FROM oportunidades o LEFT JOIN analises a ON a.oportunidade_id = o.id
                WHERE o.id = :o AND {_ABERTA}
            """), {"u": usuario_id, "o": oportunidade_id, "hoje": hoje()}).first()
    return _montar(linha) if linha else None


# --- BUSCA ---
_ACENTOS = "áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ"
_SEM_ACENTOS = "aaaaaeeeeiiiiooooouuuuc" * 2
# Onde a busca olha. As chaves das áreas já são palavras ("saude"); só "ti" precisa do nome por extenso
_TEXTO = f"""lower(translate(concat_ws(' ', o.titulo, o.orgao, o.cargo, array_to_string(o.estados, ' '),
                                       array_to_string(o.areas || o.outras_areas, ' '),
                                       CASE WHEN 'ti' = ANY(o.areas || o.outras_areas) THEN 'tecnologia informacao informatica' END,
                                       a.dados_json->>'cargo_principal', a.dados_json->>'banca_organizadora'),
                             '{_ACENTOS}', '{_SEM_ACENTOS}'))"""
_IGNORADAS = {"de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas", "ao", "os", "as", "um", "uma", "com", "para",
              "por", "concurso", "concursos", "vaga", "vagas", "edital", "seletivo", "processo", "estado", "quero"}


def _sem_acento(texto):
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def termo_de_busca(texto):
    """
    'Prefeituras de Niterói!' -> 'prefeituras niteroi'. Só letras e números, curto o bastante
    para caber no botão de próxima página. Nome de estado vira sigla, que é como sai nos títulos.
    """
    texto = re.sub(r"\bpará\b", " pa ", texto[:100].lower())  # antes de perder o acento: "para" é outra palavra
    texto = _sem_acento(texto)
    for sigla, nome in sorted(ESTADOS.items(), key=lambda e: -len(e[1])):
        if sigla not in ("PA", "BR"):
            texto = re.sub(rf"\b{_sem_acento(nome)}\b", f" {sigla.lower()} ", texto)
    termo = ""
    for palavra in dict.fromkeys(re.findall(r"[a-z0-9]{2,}", texto)):
        if palavra not in _IGNORADAS and len(termo) + len(palavra) < 38:
            termo = f"{termo} {palavra}".strip()
    return termo


def buscar(usuario_id, termo, inicio=0):
    """
    Vagas abertas com todas as palavras do termo, sem olhar os filtros da pessoa. Vale o
    começo da palavra ('enferm' acha enfermeiro); siglas de 2 letras, só inteiras.
    """
    palavras = {f"p{i}": rf"\m{p}" + (r"\M" if len(p) == 2 else "") for i, p in enumerate(termo.split())}
    with transacao() as conn:
        linhas = conn.execute(
            text(f"""
                SELECT {_CAMPOS}, a.dados_json, {_MARCAS}, count(*) OVER () AS total
                FROM oportunidades o LEFT JOIN analises a ON a.oportunidade_id = o.id
                WHERE {_ABERTA} AND {" AND ".join(f"{_TEXTO} ~ :{nome}" for nome in palavras) or "false"}
                ORDER BY o.data_inscricao_fim NULLS LAST, o.id OFFSET :inicio LIMIT :limite
            """), {"u": usuario_id, "hoje": hoje(), "inicio": inicio, "limite": VAGAS_POR_PAGINA, **palavras}).all()
    if inicio and not linhas:
        return buscar(usuario_id, termo)
    return Pagina([_montar(l) for l in linhas], inicio, linhas[0].total) if linhas else Pagina([], 0, 0)


# --- SEM INTERESSE ---
def descartar(usuario_id, oportunidade_id):
    """Tira a vaga das listas e dos avisos da pessoa. Devolve o órgão, ou None se a vaga não existe."""
    with transacao() as conn:
        orgao = conn.execute(text("SELECT COALESCE(orgao, titulo) FROM oportunidades WHERE id = :o"),
                             {"o": oportunidade_id}).scalar()
        if orgao:
            conn.execute(text("INSERT INTO descartadas (usuario_id, oportunidade_id) VALUES (:u, :o) ON CONFLICT DO NOTHING"),
                         {"u": usuario_id, "o": oportunidade_id})
    return orgao


def desfazer_descarte(usuario_id, oportunidade_id):
    with transacao() as conn:
        conn.execute(text("DELETE FROM descartadas WHERE usuario_id = :u AND oportunidade_id = :o"),
                     {"u": usuario_id, "o": oportunidade_id})


# --- VAGAS SALVAS E LEMBRETES ---
def salvar_vaga(usuario_id, oportunidade_id):
    """Devolve (prazo,), com prazo None se a vaga não informa, ou None se a inscrição já encerrou."""
    with transacao() as conn:
        linha = conn.execute(text(f"SELECT o.data_inscricao_fim FROM oportunidades o WHERE o.id = :o AND {_ABERTA}"),
                             {"o": oportunidade_id, "hoje": hoje()}).first()
        if linha:
            conn.execute(
                text("INSERT INTO salvas (usuario_id, oportunidade_id, salva_em) VALUES (:u, :o, :hoje) ON CONFLICT DO NOTHING"),
                {"u": usuario_id, "o": oportunidade_id, "hoje": hoje()})
    return tuple(linha) if linha else None


def remover_salva(usuario_id, oportunidade_id):
    with transacao() as conn:
        conn.execute(text("DELETE FROM salvas WHERE usuario_id = :u AND oportunidade_id = :o"),
                     {"u": usuario_id, "o": oportunidade_id})


def lembretes_pendentes():
    """
    Salvas que fecham em até DIAS_LEMBRETE dias: [(usuario_id, chat_id, vaga)]. No dia em
    que a pessoa salvou não lembra, porque ela acabou de ver o prazo.
    """
    with transacao() as conn:
        linhas = conn.execute(
            text(f"""
                SELECT {_CAMPOS}, a.dados_json, true AS salva, u.id AS usuario_id, u.telegram_chat_id
                FROM salvas s JOIN usuarios u ON u.id = s.usuario_id JOIN oportunidades o ON o.id = s.oportunidade_id
                     LEFT JOIN analises a ON a.oportunidade_id = o.id
                WHERE u.ativo AND {_ABERTA} AND {_NAO_DESCARTADA} AND s.salva_em < :hoje
                  AND o.data_inscricao_fim <= CAST(:hoje AS date) + {DIAS_LEMBRETE}
                  AND s.lembrada_para IS DISTINCT FROM o.data_inscricao_fim
                ORDER BY o.data_inscricao_fim, o.id
            """), {"hoje": hoje()}).all()
    return [(l.usuario_id, l.telegram_chat_id, _montar(l)) for l in linhas]


def marcar_lembrete(usuario_id, oportunidade_id, prazo):
    """Marca antes de enviar. False se outro envio já cuidou dele. prazo=None desfaz, para tentar de novo."""
    with transacao() as conn:
        return conn.execute(
            text("""UPDATE salvas SET lembrada_para = CAST(:prazo AS date)
                    WHERE usuario_id = :u AND oportunidade_id = :o AND lembrada_para IS DISTINCT FROM CAST(:prazo AS date)"""),
            {"u": usuario_id, "o": oportunidade_id, "prazo": prazo}).rowcount == 1


# --- ENTREGA DOS ALERTAS ---
def _novidades(condicao, **valores):
    """Concursos novos, já analisados, que ainda não chegaram a quem combina: [(usuario_id, chat_id, vaga)]."""
    with transacao() as conn:
        linhas = conn.execute(
            text(f"""
                SELECT {_CAMPOS}, a.dados_json, u.id AS usuario_id, u.telegram_chat_id
                FROM usuarios u JOIN preferencias_usuario p ON p.usuario_id = u.id,
                     oportunidades o JOIN analises a ON {_ANALISADA}
                WHERE u.ativo AND p.ativo AND o.novidade AND o.criado_em >= p.filtros_desde
                  AND {_ABERTA} AND {_COMBINA} AND {_AREA_PRINCIPAL} AND {_NAO_ENTREGUE} AND {condicao}
            """), {"hoje": hoje(), **valores}).all()
    return [(l.usuario_id, l.telegram_chat_id, _montar(l)) for l in linhas]


def alertas_pendentes(limite=50):
    """Os que vão agora, um por mensagem. Quem prefere o resumo diário fica de fora."""
    return _novidades("NOT p.resumo_diario ORDER BY o.id, u.id LIMIT :limite", limite=limite)


def novidades_do_resumo(usuario_id):
    """Tudo o que saiu de novo para a pessoa desde o último resumo."""
    novas = _novidades("p.usuario_id = :u ORDER BY o.data_inscricao_fim NULLS LAST, o.id", u=usuario_id)
    return [vaga for _, _, vaga in novas]


def concluir_resumo(usuario_id, vagas):
    with transacao() as conn:
        conn.execute(
            text(f"""
                INSERT INTO entregas (usuario_id, oportunidade_id, status)
                SELECT :u, unnest(CAST(:ids AS bigint[])), 'enviado'
                ON CONFLICT (usuario_id, oportunidade_id) DO UPDATE SET status = 'enviado', atualizado_em = {AGORA}
            """), {"u": usuario_id, "ids": [v.id for v in vagas]})


def reservar_entrega(usuario_id, oportunidade_id):
    """Marca a entrega antes de enviar. False se outro envio já cuidou dela: ninguém recebe repetido."""
    with transacao() as conn:
        return conn.execute(
            text(f"""
                INSERT INTO entregas AS e (usuario_id, oportunidade_id, status) VALUES (:u, :o, 'enviando')
                ON CONFLICT (usuario_id, oportunidade_id) DO UPDATE
                SET status = 'enviando', tentativas = e.tentativas + 1, atualizado_em = {AGORA}
                WHERE {_REENVIAVEL}
                RETURNING 1
            """), {"u": usuario_id, "o": oportunidade_id}).first() is not None


def concluir_entrega(usuario_id, oportunidade_id, enviada):
    with transacao() as conn:
        conn.execute(
            text(f"""UPDATE entregas SET status = :s, atualizado_em = {AGORA}
                     WHERE usuario_id = :u AND oportunidade_id = :o"""),
            {"s": "enviado" if enviada else "falhou", "u": usuario_id, "o": oportunidade_id})


# --- ADMINISTRAÇÃO ---
def numeros():
    """Totais para o painel do administrador."""
    with transacao() as conn:
        return dict(conn.execute(
            text(f"""
                SELECT (SELECT count(*) FROM usuarios) AS usuarios,
                       (SELECT count(*) FROM usuarios u JOIN preferencias_usuario p ON p.usuario_id = u.id
                        WHERE u.ativo AND p.ativo AND p.filtros_desde IS NOT NULL) AS recebendo,
                       (SELECT count(*) FROM oportunidades o WHERE {_ABERTA}) AS abertas,
                       (SELECT count(*) FROM oportunidades o JOIN analises a ON {_ANALISADA} WHERE {_ABERTA}) AS analisadas,
                       (SELECT count(*) FROM salvas) AS salvas,
                       (SELECT count(*) FROM entregas WHERE status = 'enviado') AS enviados,
                       (SELECT count(*) FROM entregas WHERE status = 'falhou') AS falhas,
                       (SELECT max(ultima) FROM coletas) AS ultima_coleta
            """), {"hoje": hoje()}).mappings().one())
