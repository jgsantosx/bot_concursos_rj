import math
import re


def interpretar_valor(valor):
    """
    Converte dinheiro em float: 5000, "R$ 5.000,00", "5.000", "5000.50".
    Devolve None se não for um valor válido (vazio, texto, negativo, infinito).
    """
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, str):
        texto = re.sub(r"[R$\s]", "", valor, flags=re.IGNORECASE)
        if "," in texto:
            texto = texto.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):  # ponto de milhar: 5.000
            texto = texto.replace(".", "")
        valor = texto
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) and numero >= 0 else None


def formatar_reais(valor):
    """1200.5 -> 'R$ 1.200,50'"""
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
