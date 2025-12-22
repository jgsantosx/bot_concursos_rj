import os
import json
import logging
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# Garante que as variáveis do .env sejam carregadas
load_dotenv()

# --- CONFIGURAÇÕES ---
ARQUIVO_HISTORICO = "vagas_enviadas.json" 
DATABASE_URL = os.getenv("DATABASE_URL")

def get_engine():
    """
    Cria a conexão com o banco de dados Neon (PostgreSQL).
    Corrige automaticamente o prefixo postgres:// para postgresql://
    """
    if not DATABASE_URL:
        return None
    
    # --- A CORREÇÃO MÁGICA ESTÁ AQUI ---
    url_final = DATABASE_URL
    if url_final.startswith("postgres://"):
        url_final = url_final.replace("postgres://", "postgresql://", 1)
    # -----------------------------------

    try:
        # Cria o motor de conexão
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
                # Cria tabela simples apenas com o Link e Data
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
            print(f"⚠️ Falha ao conectar no Banco (Usando arquivo local): {e}")
            return False
    else:
        print("⚠️ DATABASE_URL não encontrada. O bot usará apenas memória local (JSON).")
        return False

# --- FUNÇÕES PRINCIPAIS ---

def carregar_historico():
    """Lê os links já enviados (Do Banco ou do JSON)."""
    links = set()
    
    # 1. Tenta ler do Banco de Dados
    engine = get_engine()
    sucesso_db = False
    
    if engine:
        try:
            with engine.connect() as conn:
                result = conn.execute(text("SELECT link FROM historico_vagas"))
                # Transforma os resultados do banco em um conjunto de links
                for row in result:
                    links.add(row[0])
            sucesso_db = True
        except Exception as e:
            logging.error(f"Erro ao ler do banco: {e}")

    # 2. Se o banco falhar (ou estiver vazio), lê do JSON local para garantir
    #    Ou funde os dados do JSON com o Banco para não perder nada antigo
    if os.path.exists(ARQUIVO_HISTORICO):
        try:
            with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as f:
                dados_json = set(json.load(f))
                links.update(dados_json) # Junta o que tem no JSON com o Banco
        except Exception:
            pass
    
    return list(links) # Retorna como lista para manter compatibilidade

def salvar_no_historico(link_vaga):
    """Salva um novo link (No Banco e no JSON por segurança)."""
    
    # 1. Tenta salvar no Banco de Dados (PostgreSQL)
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

    # 2. SEMPRE Salva no JSON local também (Backup redundante)
    try:
        # Carrega o atual do JSON para não sobrescrever
        lista_json = set()
        if os.path.exists(ARQUIVO_HISTORICO):
             with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as f:
                lista_json = set(json.load(f))
        
        lista_json.add(link_vaga)
        
        with open(ARQUIVO_HISTORICO, "w", encoding="utf-8") as f:
            json.dump(list(lista_json), f, indent=4)
            
    except Exception as e:
        logging.error(f"Erro ao salvar backup JSON: {e}")

# Inicializa a tabela assim que o módulo é importado
inicializar_banco()