import os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env
load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")

def resetar_tudo():
    print("🧨 Iniciando limpeza total da memória...")

    # 1. Apagar JSON Local
    # O nome exato que vi no seu print é 'vagas_enviadas.json'
    arquivo_json = "vagas_enviadas.json"
    if os.path.exists(arquivo_json):
        os.remove(arquivo_json)
        print(f"✅ Arquivo local '{arquivo_json}' deletado.")
    else:
        print(f"ℹ️ Arquivo '{arquivo_json}' não encontrado (já estava limpo).")

    # 2. Limpar Tabela no Neon
    # O nome exato que vi no seu print do Neon é 'historico_vagas'
    tabela_neon = "historico_vagas"
    
    if DATABASE_URL:
        try:
            engine = create_engine(DATABASE_URL)
            with engine.connect() as conn:
                # O comando SQL agora usa o nome certo da tabela
                conn.execute(text(f"DELETE FROM {tabela_neon}"))
                conn.commit()
            print(f"✅ Banco de Dados Neon: Tabela '{tabela_neon}' esvaziada com sucesso!")
        except Exception as e:
            print(f"❌ Erro ao limpar banco: {e}")
            print("Dica: Verifique se sua DATABASE_URL no .env está correta.")
    else:
        print("⚠️ DATABASE_URL não encontrada no .env. O banco remoto não foi limpo.")

if __name__ == "__main__":
    print("⚠️ ATENÇÃO: Isso apagará TODO o histórico. O bot reenviará vagas antigas.")
    confirmacao = input("Tem certeza que deseja continuar? (s/n): ")
    if confirmacao.lower() == 's':
        resetar_tudo()
    else:
        print("Operação cancelada.")