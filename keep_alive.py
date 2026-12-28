from flask import Flask
from threading import Thread
import os # <--- Importante para ler a porta do Render

app = Flask('')

@app.route('/')
def home():
    return "Estou vivo! 🤖"

def run():
    # AQUI ESTÁ O SEGREDO:
    # Tenta pegar a porta que o Render quer. Se não tiver, usa 8080.
    port = int(os.environ.get("PORT", 8080))
    
    # host='0.0.0.0' é OBRIGATÓRIO no Render
    app.run(host='0.0.0.0', port=port)

def keep_alive():
    # daemon: não segura o processo aberto quando o bot é encerrado
    t = Thread(target=run, daemon=True)
    t.start()