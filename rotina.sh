#!/usr/bin/env bash
# Atualiza os dados e, de manhã, confere a cada 10 minutos até o Tesouro publicar o preço do dia.
# O horário de início no GitHub atrasa horas; por isso a rotina começa de madrugada e espera acordada.
set -u
ESPERA=${ESPERA:-600}          # segundos entre uma conferência e outra
LIMITE=${LIMITE:-19800}        # no máximo 5h30 por rodada (o GitHub encerra em 6h); a próxima da fila continua
ARQUIVO="https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv"
inicio=$SECONDS; volta=0; marca=""; erro=0

marca_do_arquivo() { curl -sIL -m 60 -A "Mozilla/5.0" "$ARQUIVO" | tr -d '\r' | grep -i '^\(etag\|last-modified\):' | sort | tr '\n' ' '; }

envia() {
  git add dados
  git diff --cached --quiet && return 0
  git commit -q -m "Preços e taxas de $(TZ=America/Sao_Paulo date +%d/%m/%Y)"
  local n
  for n in 1 2 3; do
    git push -q origin HEAD:main && { echo "enviado"; return 0; }
    sleep 5; git pull -q --rebase origin main || git rebase --abort
  done
  echo "o envio falhou"; return 1
}

manha() {   # de segunda a sábado, da meia-noite ao meio-dia de Brasília
  local h d; h=$(TZ=America/Sao_Paulo date +%-H); d=$(TZ=America/Sao_Paulo date +%u)
  [ "$h" -lt 12 ] && [ "$d" -le 6 ]
}

while :; do
  git fetch -q origin main && git reset -q --hard origin/main
  f=$(python3 atualiza.py falta)
  echo "$(TZ=America/Sao_Paulo date +%H:%M) falta: $f"
  if [ "$f" = preco ]; then
    nova=$(marca_do_arquivo)
    # o arquivo tem 15 MB: só baixa de novo quando mudou (ou quando não dá para saber)
    if [ -z "$nova" ] || [ "$nova" != "$marca" ]; then
      if python3 atualiza.py; then marca="$nova"; erro=0; else erro=1; fi
    elif [ $((volta % 3)) -eq 0 ]; then python3 atualiza.py taxas; fi
  elif [ "${1:-}" = tudo ]; then python3 atualiza.py
  elif [ "$f" = taxas ]; then python3 atualiza.py taxas; fi
  envia || { marca=""; erro=1; }   # sem envio, baixa de novo na próxima volta
  volta=$((volta + 1))
  [ "$erro" = 1 ] || [ "$(python3 atualiza.py falta)" = preco ] || exit 0
  manha || exit $erro
  [ $((SECONDS - inicio + ESPERA)) -lt "$LIMITE" ] || exit $erro
  sleep "$ESPERA"
done
