# Carrega o .env da pasta atual sem sobrescrever o que já veio do ambiente (uso: . scripts/carregar_env.sh).
# Formato do .env do compose: CHAVE=valor por linha; linhas vazias e comentários são ignorados.
if [ -f .env ]; then
  while IFS= read -r linha || [ -n "$linha" ]; do
    case "$linha" in '' | '#'*) continue ;; esac
    chave="${linha%%=*}"
    valor="${linha#*=}"
    valor="${valor%\"}"; valor="${valor#\"}"
    if [ -z "${!chave+x}" ]; then export "$chave=$valor"; fi
  done < .env
fi
