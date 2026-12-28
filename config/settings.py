import os

# --- COBERTURA ---
ESTADOS = {
    "AC": "Acre", "AL": "Alagoas", "AM": "Amazonas", "AP": "Amapá", "BA": "Bahia", "CE": "Ceará",
    "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MG": "Minas Gerais",
    "MS": "Mato Grosso do Sul", "MT": "Mato Grosso", "PA": "Pará", "PB": "Paraíba", "PE": "Pernambuco",
    "PI": "Piauí", "PR": "Paraná", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RO": "Rondônia",
    "RR": "Roraima", "RS": "Rio Grande do Sul", "SC": "Santa Catarina", "SE": "Sergipe", "SP": "São Paulo",
    "TO": "Tocantins", "BR": "Nacional",
}

# Páginas do PCI Concursos e os estados que cada uma traz
REGIOES = {
    "nacional": ["BR"],
    "norte": ["AC", "AM", "AP", "PA", "RO", "RR", "TO"],
    "nordeste": ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"],
    "centrooeste": ["DF", "GO", "MS", "MT"],
    "sudeste": ["ES", "MG", "RJ", "SP"],
    "sul": ["PR", "RS", "SC"],
}

# A IA classifica cada vaga nesta lista e o usuário escolhe na mesma lista: assim
# comparar os dois não custa outra chamada de IA. As chaves ficam no banco, não mude.
AREAS = {
    "ti": "Tecnologia da Informação",
    "administrativa": "Administrativa",
    "saude": "Saúde",
    "educacao": "Educação",
    "seguranca": "Segurança Pública",
    "militar": "Militar",
    "juridica": "Jurídica",
    "fiscal": "Fiscal e Controle",
    "financeira": "Contábil e Financeira",
    "engenharia": "Engenharia e Arquitetura",
    "social": "Social e Psicologia",
    "ambiental": "Agrária e Ambiental",
    "comunicacao": "Comunicação e Cultura",
    "operacional": "Operacional e Serviços Gerais",
    "estagio": "Estágio",
}

# Níveis que a pessoa pode filtrar. As chaves ficam no banco, não mude.
ESCOLARIDADES = {"fundamental": "Fundamental", "medio": "Médio", "tecnico": "Técnico", "superior": "Superior"}

SALARIOS_SUGERIDOS = [0, 2000, 3000, 5000, 8000, 12000]

# --- RITMO ---
INTERVALO_HORAS = 4           # de quanto em quanto tempo cada página é lida de novo
INTERVALO_ANALISE = 20        # segundos entre uma análise da IA e a próxima
ANALISES_POR_DIA = int(os.getenv("ANALISES_POR_DIA") or 300)  # teto de gasto com a IA
DESCANSO_COTA_MINUTOS = 30    # pausa quando o Gemini recusa por limite de uso
VAGAS_POR_PAGINA = 5          # quantas vagas a lista mostra por vez
VAGAS_NO_RESUMO = 10          # quantas novidades o resumo diário mostra; as demais ficam na lista
ESPERA_PRIMEIRA_LISTA = 3     # minutos até mostrar a quem chegou as vagas já lidas, mesmo que sejam poucas
AREAS_PRINCIPAIS = 3          # as demais áreas de um concurso grande não geram alerta, só aparecem na lista

# --- LEMBRETE DAS VAGAS SALVAS E RESUMO DIÁRIO ---
DIAS_LEMBRETE = 3             # quantos dias antes de a inscrição fechar
HORARIO_AVISOS = (9, 21)      # horário de Brasília em que eles podem ser enviados; o resumo sai no começo

# Depois destas falhas a vaga segue sem análise, marcada para conferir o edital na mão
MAX_TENTATIVAS_ANALISE = 3
MAX_TENTATIVAS_ENTREGA = 5

# VERSAO_PROMPT só registra com qual prompt cada vaga foi lida. Aumentar VERSAO_ESQUEMA refaz todas as abertas
VERSAO_PROMPT = 5
VERSAO_ESQUEMA = 4
