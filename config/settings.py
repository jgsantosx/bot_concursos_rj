# URL do PCI Concursos (Sudeste)
URL_ALVO = "https://www.pciconcursos.com.br/concursos/sudeste/"

# Palavras-chave
PALAVRAS_CHAVE = [
    "Rio de Janeiro", "RJ",
    "Informática", "TI", "Sistemas", "Desenvolvedor",
    "MOBI-Rio", "IPLANRIO", "RioSaúde",
    "Fiscal", "TCM", "Câmara"
]

IGNORAR = ["Estagiário", "Fundamental", "Professor"]

INTERVALO_HORAS = 4
HORARIOS_HEARTBEAT = ["09:00", "20:00"]

# --- NOVO: FILTRO DE DINHEIRO ---
# Defina o valor mínimo. Vagas abaixo disso serão ignoradas.
# Vagas sem salário identificado AINDA SERÃO ENVIADAS (por segurança).
SALARIO_MINIMO = 3000.00