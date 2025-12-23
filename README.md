# 🤖 Bot de Monitoramento de Concursos & Vagas

![Python](https://img.shields.io/badge/Python-3.13-blue?style=for-the-badge&logo=python)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-336791?style=for-the-badge&logo=postgresql)
![Render](https://img.shields.io/badge/Deploy-Render-46E3B7?style=for-the-badge&logo=render)
![Telegram](https://img.shields.io/badge/Telegram-Bot-2CA5E0?style=for-the-badge&logo=telegram)

> Um sistema automatizado que monitora sites de concursos e vagas de emprego, filtra oportunidades inéditas e notifica instantaneamente via Telegram.

---

### 📚 Documentação Oficial
Para detalhes técnicos aprofundados sobre a arquitetura e fluxo de dados, baixe o PDF completo:

[![Documentação](https://img.shields.io/badge/PDF-Documentação_Técnica-blue?style=for-the-badge&logo=adobeacrobatreader)](https://github.com/jgsantosx/bot_concursos_rj/blob/main/Documentacao_Bot_Concursos.pdf)

---

### 🚀 Funcionalidades Principais

* **🔍 Monitoramento Contínuo:** Busca automática de novas vagas em intervalos pré-definidos (Scheduler).
* **🧠 Memória Híbrida:** * **Primária:** Banco de Dados **PostgreSQL (Neon)** para persistência na nuvem.
    * **Backup:** Arquivo JSON local (`vagas_enviadas.json`) para redundância.
* **☁️ Arquitetura Serverless:** Hospedado no **Render** com deploy contínuo via Git.
* **🛡️ Resiliência:** Sistema de *Keep-Alive* (Flask) para evitar hibernação e tratamento automático de erros.
* **📱 Notificações:** Envio formatado via API do Telegram.

---

### 🛠️ Tecnologias Utilizadas

* **Linguagem:** Python 3.13+
* **Framework:** Flask (Keep Alive)
* **Banco de Dados:** PostgreSQL (SQLAlchemy + Psycopg2)
* **Estrutura:** Modular (MVC adaptado)
* **Libs:** `python-telegram-bot`, `schedule`, `fpdf`

---

### ⚙️ Como Rodar Localmente

Siga estes passos para rodar o projeto na sua máquina para testes ou desenvolvimento:

1.  **Clone o repositório:**
    ```bash
    git clone [https://github.com/jgsantosx/bot_concursos_rj.git](https://github.com/jgsantosx/bot_concursos_rj.git)
    cd bot_concursos_rj
    ```

2.  **Crie e ative um ambiente virtual:**
    ```bash
    python -m venv .venv
    # No Windows:
    .venv\Scripts\activate
    ```

3.  **Instale as dependências:**
    ```bash
    pip install -r requirements.txt
    ```

4.  **Configure as Variáveis de Ambiente:**
    Crie um arquivo `.env` na raiz do projeto e adicione:
    ```env
    TELEGRAM_TOKEN=seu_token_aqui
    DATABASE_URL=postgresql://usuario:senha@host/banco
    CHAT_ID=seu_id_telegram
    ```

5.  **Execute o Bot:**
    ```bash
    python src/main.py
    ```

---

### ☁️ Deploy (Produção)

O projeto está configurado para deploy automático no **Render.com**.
Toda vez que um `git push` é feito na branch `main`, o Render:
1.  Baixa a nova versão.
2.  Instala as dependências do `requirements.txt`.
3.  Reinicia o serviço sem downtime.

---

### 📂 Estrutura do Projeto

```text
BOT_CONCURSOS_RJ/
│
├── 📂 config/
│   └── settings.py          # Configurações globais do projeto
│
├── 📂 src/                  # Módulos principais (Core)
│   ├── historico.py         # Gerenciamento de Banco de Dados e JSON
│   ├── inteligencia.py      # Lógica de processamento/filtros
│   ├── logger.py            # Sistema de logs customizados
│   ├── notificador.py       # Integração com API do Telegram
│   └── scraper.py           # Robô de busca e extração de dados
│
├── 📄 main.py               # Ponto de entrada (Inicia o Scheduler)
├── 📄 requirements.txt      # Lista de dependências
├── 📄 vagas_enviadas.json   # Backup local de memória (histórico)
└── 📄 verificar_modelos.py  # Script utilitário de validação