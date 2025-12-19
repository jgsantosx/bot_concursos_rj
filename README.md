# 🤖 Bot de Concursos RJ (V6.2)

> **Status:** 🟢 Online (Deploy no Render) | **Versão:** 6.2 (Estável)

Este é um Bot de Telegram inteligente projetado para monitorar, filtrar e notificar sobre novos editais de concursos públicos no Rio de Janeiro. Ele utiliza **Web Scraping** para coleta de dados e **Inteligência Artificial (Google Gemini)** para análise semântica das vagas.

---

## 🚀 Funcionalidades Principais

- **🕵️ Web Scraping Automático:** Monitora portais de concursos em busca de novos links.
- **🧠 Análise com IA (Gemini):** Lê o texto do edital e extrai automaticamente:
  - Salário Real (Vencimento + Gratificações).
  - Área de Atuação.
  - Datas de Prova e Inscrição.
  - Resumo da vaga.
- **📡 Busca em Segundo Plano:** Permite usar comandos no Telegram sem travar o processamento.
- **🛡️ Sistema Anti-Soneca:** Possui `Keep-Alive` e `Auto-Ping` para rodar 24/7 em servidores gratuitos (Render).
- **🛑 Controle Total:** Comandos para Pausar, Continuar e Buscar manualmente.
- **📦 Envio em Lotes:** Agrupa vagas para não fazer spam no chat (Buffer de 10 em 10).

---

## 🛠️ Arquitetura do Projeto

O projeto é modularizado para facilitar a manutenção:

````text
📂 bot_concursos_rj/
│
├── 📂 src/
│   ├── scraper.py       # (O Explorador) Busca links nos sites.
│   ├── inteligencia.py  # (O Cérebro) Conecta com Google Gemini API.
│   ├── historico.py     # (A Memória) Gerencia o arquivo historico.json.
│   └── logger.py        # (A Caixa Preta) Registra logs e erros.
│
├── 📂 config/
│   └── settings.py      # Configurações globais (Salário, Intervalos).
│
├── main.py              # (O Gerente) Orquestra tudo e controla o Telegram.
├── keep_alive.py        # Servidor Flask para manter o bot acordado.
├── .env                 # Variáveis de ambiente (Senhas - NÃO COMPARTILHAR).
├── requirements.txt     # Lista de bibliotecas necessárias.
└── README.md            # Documentação do projeto.




### 🎮 Tabela de Comandos

| Comando | Descrição | Comportamento |
| :--- | :--- | :--- |
| `/start` | Iniciar | Liga o bot e verifica se a conexão está OK. |
| `/buscar` | Busca Manual | **Assíncrono:** Inicia uma busca em segundo plano e libera o chat. |
| `/pausar` | Parar | **Trava Imediata:** Interrompe o ciclo assim que a análise atual acabar. |
| `/continuar` | Retomar | Destrava o bot e volta ao ciclo automático. |
| `/config` | Status | Mostra configurações atuais (filtros, última verificação). |
| `/salario [valor]` | Filtro R$ | Define o salário mínimo. Ex: `/salario 5000`. |
| `/areas [lista]` | Filtro Área | Define palavras-chave. Ex: `/areas ti, adm`. |
| `/limpar_areas` | Reset | Apaga o filtro de áreas (busca tudo). |


## ⚙️ Instalação e Configuração

### 1. Pré-requisitos
* **Python 3.10+**
* Conta no **Google Cloud** (Para gerar a API Key do Gemini).
* Bot criado no Telegram via **[@BotFather](https://t.me/BotFather)**.

### 2. Instalação Local

```bash
# 1. Clone o repositório
git clone [https://github.com/seu-usuario/bot-concursos.git](https://github.com/seu-usuario/bot-concursos.git)

# 2. Entre na pasta do projeto
cd bot-concursos

# 3. Instale as dependências
pip install -r requirements.txt




### 3. Configuração (.env)
Crie um arquivo chamado `.env` na raiz do projeto e preencha com suas credenciais:

```ini
TELEGRAM_TOKEN=seu_token_aqui
TELEGRAM_CHAT_ID=seu_id_numerico
GEMINI_API_KEY=sua_api_key_google


Para iniciar o bot, rode o comando:

python main.py




## ☁️ Deploy (Render.com)

O projeto está otimizado para rodar no plano gratuito do Render.

1. Conecte seu repositório GitHub ao Render.
2. Crie um **Web Service** (selecione Python 3).
3. **Comando de Build:** `pip install -r requirements.txt`
4. **Comando de Start:** `python main.py`
5. Adicione as variáveis do `.env` na aba **"Environment"**.

> **Nota:** O sistema **Auto-Ping (V6.2)** garante que o bot não entre em modo de suspensão por inatividade.

---

## 🛣️ Roadmap (Futuro)

- [x] **V6.2:** Auto-Ping e Busca em Background (Async).
- [ ] **Nível 2:** Migrar memória para Banco de Dados (PostgreSQL/SQLite).
- [ ] Dashboard Web para visualização de vagas.
- [ ] Filtro de palavras negativas (Ex: ignorar "Estágio").
- [ ] IA de Auto-Diagnóstico de erros.

---

## ⚖️ Aviso Legal

Este bot utiliza dados públicos de editais de concursos. O bot respeita o intervalo de requisições (*rate limiting*) para não sobrecarregar os servidores de origem. O uso é estritamente educacional e informativo.

---

### 💡 Dica Extra
Para gerar o arquivo `requirements.txt` atualizado (necessário para o Render saber o que instalar), rode este comando no seu terminal agora:

```powershell
pip freeze > requirements.txt
````
