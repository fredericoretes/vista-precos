# vista-precos

Preços oficiais dos títulos do Tesouro Direto e taxas CDI e Selic, em arquivos pequenos, atualizados todos os dias por uma rotina automática.

| Arquivo | Conteúdo |
|---|---|
| `dados/tesouro.json` | Todos os títulos: nome, vencimento, data e preços mais recentes (`pu` = venda, `puc` = compra) e taxa |
| `dados/precos/<id>.json` | Preços de cada título, dia a dia: `[data, venda, compra]` |
| `dados/taxas.json` | CDI e Selic em % ao dia |

Fontes: [Tesouro Transparente](https://www.tesourotransparente.gov.br/) e [Banco Central do Brasil](https://www.bcb.gov.br/). Não há nenhum dado pessoal aqui.
