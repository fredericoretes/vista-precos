"""Baixa os preços oficiais do Tesouro Direto e as taxas CDI e Selic e grava em arquivos pequenos.

Fontes públicas:
  - Tesouro Transparente (preços e taxas dos títulos do Tesouro Direto)
  - Banco Central do Brasil (séries 12 = CDI e 11 = Selic, em % ao dia; 433 = IPCA e 189 = IGP-M, em % ao mês)

Se uma fonte falhar, os arquivos dela continuam como estavam.

Uso:
  python3 atualiza.py          baixa tudo
  python3 atualiza.py taxas    baixa só o CDI e a Selic
  python3 atualiza.py falta    não baixa nada; diz o que falta: "preco", "taxas" ou "nada"
"""
import csv, io, json, os, re, sys, time, urllib.request
from datetime import date, datetime, timedelta, timezone

URL_TD = ("https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/"
          "resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv")
URL_BC = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{s}/dados?formato=json&dataInicial={i}&dataFinal={f}"
PASTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados")
HOJE = date.today()
DESDE = "2025-12-01"  # fixo: quem já usa um título não perde os preços antigos
# valor atualizado (VNA) dos títulos ligados à inflação: R$ 1.000,00 em julho de 2000, corrigidos mês a mês. Ponto de partida: dezembro de 2025
VNA_BASE = {"ipca": (433, 4570.147209), "igpm": (189, 6452.526049)}
ANTIGO = "2016-01-01"  # preços e CDI de antes de DESDE ficam à parte (dados/antigos), só para quem informa compras antigas


def baixa(url, tentativas=4):
    erro = None
    for n in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as e:  # rede instável: tenta de novo
            erro = e
            time.sleep(5 * (n + 1))
    raise RuntimeError(f"não foi possível baixar {url.split('?')[0]}: {erro}")


def iso(d):
    return f"{d[6:10]}-{d[3:5]}-{d[0:2]}"


def num(t):
    t = (t or "").strip().replace(".", "").replace(",", ".")
    return float(t) if t else None


def grava(nome, dados):
    caminho = os.path.join(PASTA, nome)
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf8") as f:
        json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))


def le(nome):
    try:
        with open(os.path.join(PASTA, nome), encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def nome_titulo(tipo, venc):
    """Nome como aparece no site do Tesouro. Renda+ e Educa+ usam o ano em que os pagamentos começam."""
    ano = int(venc[:4])
    if "Renda+" in tipo:
        ano -= 19
    elif "Educa+" in tipo:
        ano -= 4
    return f"{tipo} {ano}"


def id_titulo(tipo, venc):
    base = re.sub(r"[^a-z0-9]+", "-", tipo.lower().replace("+", " mais ")).strip("-")
    return f"{base}-{venc}"


def tesouro():
    texto = baixa(URL_TD).decode("latin-1")
    series, antigas = {}, {}
    for r in csv.DictReader(io.StringIO(texto), delimiter=";"):
        dia = iso(r["Data Base"])
        if dia < ANTIGO:
            continue
        venda, compra = num(r["PU Venda Manha"]), num(r["PU Compra Manha"])
        if not venda or venda <= 0:
            continue
        chave = (r["Tipo Titulo"].strip(), iso(r["Data Vencimento"]))
        if dia < DESDE:
            antigas.setdefault(chave, []).append([dia, compra or venda])
            continue
        series.setdefault(chave, []).append((dia, venda, compra or venda, num(r["Taxa Compra Manha"])))
    if len(series) < 20:
        raise RuntimeError(f"poucos títulos no arquivo do Tesouro ({len(series)})")
    ultimo = max(s[-1][0] for s in map(sorted, series.values()))
    antes = le("tesouro.json")
    if antes and antes["em"] > ultimo:
        raise RuntimeError("o arquivo do Tesouro está mais antigo do que o já gravado")
    titulos = []
    for (tipo, venc), serie in sorted(series.items(), key=lambda x: (x[0][0], x[0][1])):
        serie.sort()
        cod, (dia, venda, compra, taxa) = id_titulo(tipo, venc), serie[-1]
        titulos.append({"id": cod, "nome": nome_titulo(tipo, venc), "venc": venc, "em": dia, "pu": venda, "puc": compra, "taxa": taxa})
        grava(f"precos/{cod}.json", {"id": cod, "p": [[d, v, c] for d, v, c, _ in serie]})
        grava(f"antigos/{cod}.json", {"id": cod, "p": sorted(antigas.get((tipo, venc), []))})
    nomes = [t["nome"] for t in titulos]
    if len(set(nomes)) != len(nomes):
        raise RuntimeError("há títulos com o mesmo nome")
    grava("tesouro.json", {"em": ultimo, "titulos": titulos})
    return ultimo


def cdi_antigo():
    """CDI de antes de DESDE. Não muda mais: baixa uma vez só. O Banco Central aceita no máximo 10 anos por pedido."""
    if (le("antigos/cdi.json") or {}).get("p"):
        return "já gravado"
    br, lista = (lambda d: d.strftime("%d/%m/%Y")), []
    ini, fim = date.fromisoformat(ANTIGO), date.fromisoformat(DESDE) - timedelta(days=1)
    while ini <= fim:
        ate = min(date(ini.year + 4, 12, 31), fim)
        for n in range(4):
            try:
                lista += [[iso(x["data"]), float(x["valor"])] for x in json.loads(baixa(URL_BC.format(s=12, i=br(ini), f=br(ate))))]
                break
            except (ValueError, KeyError, TypeError):
                if n == 3:
                    raise RuntimeError("resposta inesperada do Banco Central para o CDI antigo")
                time.sleep(5 * (n + 1))
        ini = ate + timedelta(days=1)
    if len(lista) < 2300:
        raise RuntimeError(f"CDI antigo incompleto ({len(lista)} dias)")
    grava("antigos/cdi.json", {"p": lista})
    return f"{len(lista)} dias"


def vna():
    """VNA por mês: [["2025-12", valor], ...]. O IPCA de um mês corrige o dia 15 do mês seguinte; o IGP-M, o dia 1º."""
    saida = {}
    for nome, (serie, base) in VNA_BASE.items():
        lista, v = [["2025-12", base]], base
        for n in range(4):
            try:
                meses = json.loads(baixa(URL_BC.format(s=serie, i="01/12/2025", f=HOJE.strftime("%d/%m/%Y"))))
                break
            except ValueError:
                if n == 3:
                    raise RuntimeError(f"resposta inesperada do Banco Central para {nome}")
                time.sleep(5 * (n + 1))
        for x in meses:
            a, m = int(x["data"][6:10]), int(x["data"][3:5]) + 1
            v *= 1 + float(x["valor"]) / 100
            lista.append([f"{a + (m > 12)}-{m - 12 * (m > 12):02d}", round(v, 6)])
        for (p, _), (q, _) in zip(lista, lista[1:]):
            if (int(q[:4]) * 12 + int(q[5:])) - (int(p[:4]) * 12 + int(p[5:])) != 1:
                raise RuntimeError(f"falta um mês na inflação ({nome})")
        saida[nome] = lista
    return saida


def taxas():
    br = lambda d: d.strftime("%d/%m/%Y")
    saida = {}
    for nome, serie in (("cdi", 12), ("selic", 11)):
        url = URL_BC.format(s=serie, i=br(date.fromisoformat(DESDE)), f=br(HOJE))
        erro = None
        for n in range(4):  # o Banco Central às vezes responde uma página de erro com sucesso
            try:
                lista = json.loads(baixa(url))
                saida[nome] = [[iso(x["data"]), float(x["valor"])] for x in lista]
                erro = None
                break
            except (ValueError, KeyError, TypeError) as e:
                erro = e
                time.sleep(5 * (n + 1))
        if erro or len(saida.get(nome, [])) < 200:
            raise RuntimeError(f"resposta inesperada do Banco Central para {nome}: {erro}")
    ultimo = min(saida["cdi"][-1][0], saida["selic"][-1][0])
    try:
        saida["vna"] = vna()
    except Exception as e:  # a inflação sai uma vez por mês: sem resposta, vale a última já gravada
        print("Inflação FALHOU:", e)
        saida["vna"] = (le("taxas.json") or {}).get("vna", {})
    grava("taxas.json", saida)
    return ultimo


def feriados(ano):
    """Feriados nacionais e os dias em que o Tesouro Direto não publica preço (24 e 31 de dezembro)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    m = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    n = (a + 11 * h + 22 * m) // 451
    x = h + m - 7 * n + 114
    pascoa = date(ano, x // 31, x % 31 + 1)
    fixos = ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 24), (12, 25), (12, 31))
    return {date(ano, mm, dd) for mm, dd in fixos} | {pascoa + timedelta(days=k) for k in (-48, -47, -2, 60)}


def dia_esperado(hoje):
    """Último dia com preço antes de hoje: é o que o Tesouro publica na manhã de hoje."""
    d = hoje - timedelta(days=1)
    while d.weekday() > 4 or d in feriados(d.year):
        d -= timedelta(days=1)
    return d.isoformat()


def falta(hoje=None):
    hoje = hoje or datetime.now(timezone(timedelta(hours=-3))).date()  # horário de Brasília
    alvo, t, x = dia_esperado(hoje), le("tesouro.json") or {}, le("taxas.json") or {}
    if t.get("em", "") < alvo:
        return "preco"
    return "taxas" if any((x.get(k) or [[""]])[-1][0] < alvo for k in ("cdi", "selic")) else "nada"


MODO = sys.argv[1] if len(sys.argv) > 1 else ""
if MODO == "falta":
    print(falta())
    sys.exit(0)

try:
    print("CDI antigo:", cdi_antigo())
except Exception as e:
    print("CDI antigo FALHOU:", e)  # tenta de novo na próxima rodada

velho = False
for rotulo, funcao, arquivo in (("Tesouro", tesouro, "tesouro.json"), ("Taxas", taxas, "taxas.json")):
    if MODO == "taxas" and rotulo == "Tesouro":
        continue
    try:
        print(rotulo, "atualizado até", funcao())
    except Exception as e:
        print(rotulo, "FALHOU:", e)
        d = le(arquivo)
        ult = (d or {}).get("em") or ((d or {}).get("cdi") or [["0000-00-00"]])[-1][0]
        # só avisa (falha da rotina) quando os dados já estão velhos
        if ult < (HOJE - timedelta(days=7)).isoformat():
            velho = True
sys.exit(1 if velho else 0)
