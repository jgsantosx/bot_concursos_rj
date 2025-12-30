import os
import logging
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# Garante que as variáveis do .env sejam carregadas
load_dotenv()

# --- CONFIGURAÇÕES ---
DATABASE_URL = os.getenv("DATABASE_URL")

def get_engine():
    """
    Cria a conexão com o banco de dados Neon (PostgreSQL).
    Corrige automaticamente o prefixo postgres:// para postgresql://
    """
    if not DATABASE_URL:
        logging.error("DATABASE_URL não encontrada no arquivo .env")
        return None
    
    # Ajuste para compatibilidade do SQLAlchemy com URLs do Heroku/Neon
    url_final = DATABASE_URL
    if url_final.startswith("postgres://"):
        url_final = url_final.replace("postgres://", "postgresql://", 1)

    try:
        engine = create_engine(url_final, echo=False)
        return engine
    except Exception as e:
        logging.error(f"Erro ao criar engine do banco: {e}")
        return None

def inicializar_banco():
    """Cria a tabela de vagas se ela não existir no banco."""
    engine = get_engine()
    if engine:
        try:
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS historico_vagas (
                        link TEXT PRIMARY KEY,
                        data_envio TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                """))
                conn.commit()
            print("✅ Banco de Dados (Neon) conectado e tabela verificada.")
            return True
        except Exception as e:
            print(f"⚠️ Falha ao inicializar o Banco: {e}")
            return False
    return False

# --- FUNÇÕES PRINCIPAIS ---

def carregar_historico():
    """Lê os links já enviados diretamente do Banco de Dados."""
    links = set()
    engine = get_engine()
    
    if engine:
        try:
            with engine.connect() as conn:
                result = conn.execute(text("SELECT link FROM historico_vagas"))
                for row in result:
                    links.add(row[0])
        except Exception as e:
            logging.error(f"Erro ao ler do banco: {e}")
    
    return list(links)

def salvar_no_historico(link_vaga):
    """Salva um novo link exclusivamente no Banco de Dados."""
    engine = get_engine()
    if engine:
        try:
            with engine.connect() as conn:
                # O comando ignora se o link já existir (ON CONFLICT)
                conn.execute(text("""
                    INSERT INTO historico_vagas (link) 
                    VALUES (:link) 
                    ON CONFLICT (link) DO NOTHING
                """), {"link": link_vaga})
                conn.commit()
        except Exception as e:
            logging.error(f"Erro ao salvar no banco: {e}")

# Inicializa a tabela assim que o módulo é importado
inicializar_banco()