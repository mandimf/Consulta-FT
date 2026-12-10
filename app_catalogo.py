import hmac
import json
import os
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.request import urlopen

import pandas as pd
import streamlit as st
from fpdf import FPDF

# =============================================================================
# BLOCO 1: CONFIGURAÇÃO, LOGOS, LINKS EXTERNOS E BASE OFICIAL DE PRODUTOS
# (Para alterar produtos, garantias, preços de análises ou links CRM/BI, edite só este bloco)
# =============================================================================
LOGO_FULL_CANDIDATES = ["logo_cfs.jpg", "logo_cfs.png"]
LOGO_ICON_CANDIDATES = ["logo_cfs_icon.jpg", "logo_cfs_icon.png"]


def _resolver_arquivo(candidatos: List[str]) -> Optional[str]:
    for caminho in candidatos:
        if os.path.exists(caminho):
            return caminho
    return None


PAGE_ICON = _resolver_arquivo(LOGO_ICON_CANDIDATES) or "🌐"

st.set_page_config(
    page_title="Portal Comercial & Técnico — CFS",
    page_icon=PAGE_ICON,
    layout="wide",
)

# Links externos (cole aqui as URLs oficiais de CRM e BI)
EXTERNAL_LINKS: Dict[str, str] = {
    "crm": "",
    "bi": "",
}

ESTUFA_TARIFA_BRL = 269.00

# Base Oficial Atual (8 Produtos)
# Unidades suportadas em 'garantias_estruturadas':
#   - "%"     -> exibe % no catálogo e entrega em ppm (dosagem * valor * 10)
#   - "mg/kg" -> exibe mg/kg no catálogo e entrega em ppm (dosagem * (valor / 1000))
#   - "UFC/g" -> exibe UFC/g no catálogo e mantém UFC/g sem cálculo na entrega
FT_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "FT-01",
        "categoria": "Xtendra",
        "produto": "XTENDRA 108 BR",
        "garantias": "BHT: Mín. 98%",
        "ativos": ["BHT"],
        "garantias_estruturadas": [
            {"ativo": "BHT", "operador": "Mín.", "valor": 98.0, "unidade": "%", "texto_val": "98%"},
        ],
    },
    {
        "id": "FT-02",
        "categoria": "NaSure",
        "produto": "NASURE 580 - BASE GIRASSOL / LIVRE OGM",
        "garantias": "Tocoferol: Mín. 25,2%",
        "ativos": ["Tocoferol"],
        "garantias_estruturadas": [
            {"ativo": "Tocoferol", "operador": "Mín.", "valor": 25.2, "unidade": "%", "texto_val": "25,2%"},
        ],
    },
    {
        "id": "FT-03",
        "categoria": "NovaMold",
        "produto": "NOVAMOLD P98",
        "garantias": "Propionato de Cálcio: Mín. 98% / Ácido Propiônico: Mín. 70%",
        "ativos": ["Propionato de Cálcio", "Ácido Propiônico"],
        "garantias_estruturadas": [
            {"ativo": "Propionato de Cálcio", "operador": "Mín.", "valor": 98.0, "unidade": "%", "texto_val": "98%"},
            {"ativo": "Ácido Propiônico", "operador": "Mín.", "valor": 70.0, "unidade": "%", "texto_val": "70%"},
        ],
    },
    {
        "id": "FT-04",
        "categoria": "SalPlus",
        "produto": "SALPLUS LIQUIDO L",
        "garantias": "Ácido Fórmico: Mín. 8,5% / Formaldeído: Mín. 33%",
        "ativos": ["Ácido Fórmico", "Formaldeído"],
        "garantias_estruturadas": [
            {"ativo": "Ácido Fórmico", "operador": "Mín.", "valor": 8.5, "unidade": "%", "texto_val": "8,5%"},
            {"ativo": "Formaldeído", "operador": "Mín.", "valor": 33.0, "unidade": "%", "texto_val": "33%"},
        ],
    },
    {
        "id": "FT-05",
        "categoria": "Dresbond",
        "produto": "DRESBOND ACN",
        "garantias": "Polimetilcarbamida: Mín. 97% / Nitrogênio Total: Mín. 26%",
        "ativos": ["Polimetilcarbamida", "Nitrogênio Total"],
        "garantias_estruturadas": [
            {"ativo": "Polimetilcarbamida", "operador": "Mín.", "valor": 97.0, "unidade": "%", "texto_val": "97%"},
            {"ativo": "Nitrogênio Total", "operador": "Mín.", "valor": 26.0, "unidade": "%", "texto_val": "26%"},
        ],
    },
    {
        "id": "FT-06",
        "categoria": "Enersupra",
        "produto": "ENERSUPRA EP",
        "garantias": "Propilenoglicol: Mín. 60%",
        "ativos": ["Propilenoglicol"],
        "garantias_estruturadas": [
            {"ativo": "Propilenoglicol", "operador": "Mín.", "valor": 60.0, "unidade": "%", "texto_val": "60%"},
        ],
    },
    {
        "id": "FT-07",
        "categoria": "Inoculantes",
        "produto": "SILOPRO",
        "garantias": (
            "Lactobacillus buchneri: Mín. 3,0x10¹⁰ UFC/g / "
            "Lactobacillus curvatus: Mín. 6,0x10⁹ UFC/g / "
            "Pediococcus acidilactici: Mín. 9,0x10⁹ UFC/g / "
            "Propionibacterium acidipropionici: Mín. 3,0x10¹⁰ UFC/g"
        ),
        "ativos": [
            "Lactobacillus buchneri",
            "Lactobacillus curvatus",
            "Pediococcus acidilactici",
            "Propionibacterium acidipropionici",
        ],
        "garantias_estruturadas": [
            {"ativo": "Lactobacillus buchneri", "operador": "Mín.", "valor": 3.0e10, "unidade": "UFC/g", "texto_val": "3,0x10¹⁰ UFC/g"},
            {"ativo": "Lactobacillus curvatus", "operador": "Mín.", "valor": 6.0e9, "unidade": "UFC/g", "texto_val": "6,0x10⁹ UFC/g"},
            {"ativo": "Pediococcus acidilactici", "operador": "Mín.", "valor": 9.0e9, "unidade": "UFC/g", "texto_val": "9,0x10⁹ UFC/g"},
            {"ativo": "Propionibacterium acidipropionici", "operador": "Mín.", "valor": 3.0e10, "unidade": "UFC/g", "texto_val": "3,0x10¹⁰ UFC/g"},
        ],
    },
    {
        "id": "FT-08",
        "categoria": "Especialidades",
        "produto": "PROPIONATO DE CROMO",
        "garantias": "Cromo: Mín. 4.000 mg/kg",
        "ativos": ["Cromo"],
        "garantias_estruturadas": [
            {"ativo": "Cromo", "operador": "Mín.", "valor": 4000.0, "unidade": "mg/kg", "texto_val": "4.000 mg/kg"},
        ],
    },
]

# Pares de dupla declaração (excluído na soma total de ativos para evitar duplicidade)
PARES_DUPLA_DECLARACAO: List[Tuple[str, str]] = [
    ("Propionato de Cálcio", "Ácido Propiônico"),
    ("Formiato de Cálcio", "Ácido Fórmico"),
    ("Nitrogênio Total", "Polimetilcarbamida"),
]

# 20 Análises Oficiais SBRF-PD-006
ANALYSES_20: List[Dict[str, Any]] = [
    {"id": "peroxido", "short": "Peróxido", "name": "Índice de Peróxido", "price": 74.43},
    {"id": "acidez", "short": "Acidez", "name": "Índice de Acidez", "price": 35.14},
    {"id": "anisidina", "short": "Anisidina", "name": "Anisidina", "price": 167.57},
    {"id": "rancimat", "short": "Rancimat", "name": "Rancimat", "price": 900.00},
    {"id": "oxipres", "short": "Oxipres", "name": "Oxipres", "price": 926.66},
    {"id": "aw", "short": "aW", "name": "Atividade de Água (aW)", "price": 66.15},
    {"id": "umidade", "short": "Umidade", "name": "Teor de Umidade", "price": 28.93},
    {"id": "bha", "short": "BHA", "name": "BHA", "price": 513.87},
    {"id": "bht", "short": "BHT", "name": "BHT", "price": 513.87},
    {"id": "etoxiquim", "short": "Etoxiquim", "name": "Etoxiquim", "price": 513.87},
    {"id": "tbhq", "short": "TBHQ", "name": "TBHQ", "price": 513.87},
    {"id": "propil", "short": "Propilgalato", "name": "Propilgalato", "price": 500.00},
    {"id": "formal", "short": "Formaldeído", "name": "Formaldeído", "price": 570.97},
    {"id": "tocoferois", "short": "Tocoferóis", "name": "Tocoferóis", "price": 647.76},
    {"id": "ac_sorbico", "short": "Ác. Sórbico", "name": "Ác. Sórbico", "price": 355.76},
    {"id": "ac_prop", "short": "Ác. Propiônico", "name": "Ác. Propiônico", "price": 285.51},
    {"id": "ac_formico", "short": "Ác. Fórmico", "name": "Ác. Fórmico", "price": 285.51},
    {"id": "salmonela", "short": "Salmonela", "name": "Pesquisa Salmonela", "price": 248.07},
    {"id": "entero", "short": "Entero", "name": "Contagem Entero", "price": 124.04},
    {"id": "bolores", "short": "Bolores", "name": "Contagem Bolores", "price": 108.28},
]

PRODUTOS_NOMES = [p["produto"] for p in FT_CATALOG]
MAPA_FT = {p["produto"]: p for p in FT_CATALOG}

# Configuração da planilha Google Sheets (Base_Consolidada e Garantias_Ativos)
# Ajuste SHEET_ID_CONSOLIDADA ou os nomes das abas/colunas se a estrutura mudar.
SHEET_ID_CONSOLIDADA = "1qXtNmFfyN7TDlPVhoWpsG6eEu9HiarJX"
ABA_BASE_CONSOLIDADA = "Base_Consolidada"
ABA_GARANTIAS_ATIVOS = "Garantias_Ativos"

COLUNAS_OBRIGATORIAS_BASE = [
    "COD_ITEM",
    "LINHA",
    "CATEGORIA_FT",
    "PRODUTO_FT",
    "ESTADO_FISICO",
    "GARANTIAS_ATIVOS",
    "LIMITE_REGULATORIO",
    "COMPOSICAO_FT",
]

# Aliases aceitos para normalizar variações de cabeçalho na planilha sem quebrar a leitura
ALIASES_COLUNAS_BASE: Dict[str, List[str]] = {
    "COD_ITEM": ["COD_ITEM", "ID_PRODUTO", "CODIGO", "COD"],
    "LINHA": ["LINHA", "LINE"],
    "CATEGORIA_FT": ["CATEGORIA_FT", "CATEGORIA", "LINHA_FT"],
    "PRODUTO_FT": ["PRODUTO_FT", "PRODUTO", "NOME", "ITEM"],
    "ESTADO_FISICO": ["ESTADO_FISICO", "ESTADO", "APRESENTACAO"],
    "GARANTIAS_ATIVOS": ["GARANTIAS_ATIVOS", "GARANTIAS", "NIVEIS_DE_GARANTIA"],
    "LIMITE_REGULATORIO": ["LIMITE_REGULATORIO", "LIMITE"],
    "COMPOSICAO_FT": ["COMPOSICAO_FT", "COMPOSICAO"],
}


# =============================================================================
# BLOCO 2: REGRAS DE NEGÓCIO, FORMATAÇÃO BRASILEIRA E PTAX BCB
# (Para alterar fórmulas de cálculo, conversões ou PTAX, edite só este bloco)
# =============================================================================
def fmt_br(valor: float, casas: int = 2) -> str:
    val = 0.0 if pd.isna(valor) else float(valor)
    texto = f"{val:,.{casas}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def parse_numero_br(texto: Any, padrao: float = 0.0, minimo: float = 0.0) -> float:
    if texto is None:
        return max(float(padrao), float(minimo))
    limpo = re.sub(r"[^\d,.-]", "", str(texto).strip())
    if not limpo:
        return max(float(padrao), float(minimo))
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", limpo):
        limpo = limpo.replace(".", "")
    elif limpo.count(".") > 1:
        limpo = limpo.replace(".", "")
    try:
        val = float(limpo)
        if pd.isna(val) or val in (float("inf"), float("-inf")):
            return max(float(padrao), float(minimo))
        return max(val, float(minimo))
    except ValueError:
        return max(float(padrao), float(minimo))


@st.cache_data(ttl=1800, show_spinner=False)
def buscar_ptax_bcb() -> Tuple[Optional[float], str]:
    """Consulta a última PTAX venda oficial na API pública Olinda do Banco Central do Brasil."""
    try:
        fim = date.today()
        inicio = fim - timedelta(days=10)
        url = (
            "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
            f"CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
            f"?@dataInicial='{inicio.strftime('%m-%d-%Y')}'"
            f"&@dataFinalCotacao='{fim.strftime('%m-%d-%Y')}'&$top=100&$format=json"
        )
        with urlopen(url, timeout=6) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        lista = payload.get("value", [])
        if not lista:
            return None, "Sem cotação recente"
        ultima = lista[-1]
        venda = float(ultima.get("cotacaoVenda", 0.0))
        dt_ref = str(ultima.get("dataHoraCotacao", "")).split(" ")[0]
        if venda > 0:
            return venda, f"PTAX BCB ({dt_ref})"
        return None, "Cotação inválida"
    except Exception:
        return None, "Manual (offline)"


def calcular_volumes_ecossistema(eco_key: str, params: Dict[str, float]) -> Dict[str, float]:
    if eco_key == "fabrica_racao":
        return {
            "Aves": max(0.0, float(params.get("vol_aves", 0.0))),
            "Suínos": max(0.0, float(params.get("vol_suinos", 0.0))),
            "Ruminantes": max(0.0, float(params.get("vol_ruminantes", 0.0))),
            "Pet": max(0.0, float(params.get("vol_pet", 0.0))),
        }
    if eco_key == "avicultura":
        aves_mes = max(0.0, float(params.get("aves_dia", 0.0))) * max(0.0, float(params.get("dias_mes", 0.0)))
        racao_ton = (aves_mes * max(0.0, float(params.get("consumo_ave", 0.0)))) / 1000.0
        mp_ton = (
            (aves_mes * max(0.0, float(params.get("peso_ave", 0.0))))
            * (max(0.0, float(params.get("rend_mp", 0.0))) / 100.0)
        ) / 1000.0
        return {
            "Fábrica de Ração": racao_ton,
            "Matéria-Prima FFO": mp_ton,
            "Farinha de Vísceras (FV)": mp_ton * (max(0.0, float(params.get("rend_fv", 0.0))) / 100.0),
            "Farinha de Penas (FPS)": mp_ton * (max(0.0, float(params.get("rend_fps", 0.0))) / 100.0),
            "Óleo de Frango": mp_ton * (max(0.0, float(params.get("rend_oleo", 0.0))) / 100.0),
        }
    if eco_key == "ffo_bovinos":
        mp = max(0.0, float(params.get("mp_bov", 0.0)))
        return {
            "Matéria-Prima Bovina": mp,
            "Farinha de Carne e Ossos (FCO)": mp * (max(0.0, float(params.get("rend_fco", 0.0))) / 100.0),
            "Sebo Bovino": mp * (max(0.0, float(params.get("rend_sebo", 0.0))) / 100.0),
        }
    mp = max(0.0, float(params.get("mp_sui", 0.0)))
    return {
        "Matéria-Prima Suína": mp,
        "Farinha Suína": mp * (max(0.0, float(params.get("rend_far_sui", 0.0))) / 100.0),
        "Gordura Suína": mp * (max(0.0, float(params.get("rend_gord_sui", 0.0))) / 100.0),
    }


def calcular_entrega_ativos(produto_nome: str, dosagem_kg_ton: float) -> Dict[str, Any]:
    """
    Regras de entrega por unidade:
      - '%'     -> exibe em ppm (dosagem * valor * 10)
      - 'mg/kg' -> exibe em ppm (dosagem * (valor / 1000))
      - 'UFC/g' -> mantém UFC/g declarado (sem cálculo de diluição)
    Aplica exclusão de dupla declaração na soma total de ppm.
    """
    ft = MAPA_FT.get(produto_nome)
    if not ft:
        return {"detalhe": "Sem garantia declarada", "ppm_total": 0.0, "nota_dupla": ""}

    dose = max(0.0, float(dosagem_kg_ton or 0.0))
    garantias = ft.get("garantias_estruturadas", [])
    ativos_presentes = {g["ativo"] for g in garantias}

    excluidos = set()
    notas_dupla: List[str] = []
    for exc, mant in PARES_DUPLA_DECLARACAO:
        if exc in ativos_presentes and mant in ativos_presentes:
            excluidos.add(exc)
            notas_dupla.append(f"{exc} não somado por equivalência a {mant}")

    partes: List[str] = []
    ppm_total = 0.0

    for g in garantias:
        ativo = g["ativo"]
        val = float(g["valor"])
        un = g["unidade"]
        if un == "%":
            ppm_val = dose * val * 10.0
            partes.append(f"{ativo}: {fmt_br(ppm_val, 1)} ppm")
            if ativo not in excluidos:
                ppm_total += ppm_val
        elif un.lower() == "mg/kg":
            ppm_val = dose * (val / 1000.0)
            partes.append(f"{ativo}: {fmt_br(ppm_val, 2)} ppm")
            if ativo not in excluidos:
                ppm_total += ppm_val
        elif un.upper() == "UFC/G":
            partes.append(f"{ativo}: {g.get('texto_val', '')} (sem cálculo)")
        else:
            partes.append(f"{ativo}: {g.get('texto_val', '')}")

    return {
        "detalhe": " | ".join(partes) if partes else "Sem garantia declarada",
        "ppm_total": ppm_total,
        "nota_dupla": "; ".join(notas_dupla),
    }


def _normalizar_cabecalhos_base(df: pd.DataFrame) -> pd.DataFrame:
    """Padroniza nomes de colunas usando aliases quando necessário."""
    df_norm = df.copy()
    df_norm.columns = [re.sub(r"\s+", "_", str(c).strip()).upper() for c in df_norm.columns]
    renomear: Dict[str, str] = {}
    for canonico, aliases in ALIASES_COLUNAS_BASE.items():
        if canonico in df_norm.columns:
            continue
        for alias in aliases:
            al_up = alias.upper()
            if al_up in df_norm.columns:
                renomear[al_up] = canonico
                break
    if renomear:
        df_norm = df_norm.rename(columns=renomear)
    return df_norm


@st.cache_data(ttl=300, show_spinner=False)
def carregar_base_consolidada_sheets(
    sheet_id: str = SHEET_ID_CONSOLIDADA,
    aba_base: str = ABA_BASE_CONSOLIDADA,
) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """
    Lê a aba Base_Consolidada via CSV público do Google Sheets e valida as colunas
    obrigatórias com diagnóstico claro para o usuário.
    """
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={aba_base}"
    try:
        df_raw = pd.read_csv(url)
    except Exception as exc:
        return (
            None,
            f"Não foi possível ler a planilha online (ID: {sheet_id}).\n\n"
            f"**Detalhe:** {exc}\n\n"
            f"Verifique se a planilha está compartilhada como **Qualquer pessoa com o link (Leitor)** "
            f"e se possui as abas `{ABA_BASE_CONSOLIDADA}` e `{ABA_GARANTIAS_ATIVOS}`.",
        )

    df_norm = _normalizar_cabecalhos_base(df_raw)
    ausentes = [col for col in COLUNAS_OBRIGATORIAS_BASE if col not in df_norm.columns]
    if ausentes:
        return (
            None,
            f"Não foi possível ler a planilha online (ID: {sheet_id}).\n\n"
            f"**Detalhe:** Colunas obrigatórias ausentes em '{aba_base}': {ausentes}\n\n"
            f"Verifique se a planilha está compartilhada como **Qualquer pessoa com o link (Leitor)** "
            f"e se possui as abas `{ABA_BASE_CONSOLIDADA}` e `{ABA_GARANTIAS_ATIVOS}`.",
        )

    for col in COLUNAS_OBRIGATORIAS_BASE:
        df_norm[col] = df_norm[col].fillna("").astype(str).str.strip()

    df_norm = df_norm[df_norm["PRODUTO_FT"] != ""].reset_index(drop=True)
    return df_norm, None


# =============================================================================
# BLOCO 3: GERAÇÃO DE PROPOSTA COMERCIAL EM PDF (PADRÃO CFS)
# (Para alterar o layout do PDF comercial/técnico, edite só este bloco)
# =============================================================================
def pdf_safe(texto: Any) -> str:
    s = (
        str(texto or "")
        .replace("—", "-")
        .replace("–", "-")
        .replace("•", "-")
        .replace("¹⁰", "^10")
        .replace("⁹", "^9")
    )
    return s.encode("latin-1", "replace").decode("latin-1")


class PropostaCFSPDF(FPDF):
    def footer(self) -> None:
        self.set_y(-18)
        self.set_draw_color(210, 215, 220)
        self.line(15, self.get_y(), 195, self.get_y())
        self.ln(3)
        self.set_font("Helvetica", "B", 8)
        self.set_text_color(100, 110, 120)
        self.cell(0, 5, "BRINGING SCIENCE TO EVERYDAY LIFE", align="C", ln=0)


def gerar_pdf_proposta(
    consultor: str,
    cliente: str,
    cnpj: str,
    contato: str,
    incoterm: str,
    destino: str,
    pagamento: str,
    validade_str: str,
    obs_gerais: str,
    ptax: float,
    itens: List[Dict[str, Any]],
    modo_tecnico: bool = False,
) -> bytes:
    pdf = PropostaCFSPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=24)
    pdf.set_margins(15, 14, 15)
    pdf.add_page()

    pdf.set_xy(15, 14)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(124, 45, 18)
    pdf.cell(115, 8, pdf_safe("Proposta Comercial"), ln=1)

    pdf.set_x(15)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(90, 95, 105)
    pdf.cell(
        115,
        5,
        pdf_safe(f"Emissão: {datetime.now().strftime('%d/%m/%Y')} | PTAX ref.: R$ {fmt_br(ptax, 4)}"),
        ln=0,
    )

    logo_path = _resolver_arquivo(LOGO_FULL_CANDIDATES)
    logo_ok = False
    if logo_path:
        try:
            pdf.image(logo_path, x=150, y=11, w=45)
            logo_ok = True
        except Exception:
            logo_ok = False

    if not logo_ok:
        pdf.set_xy(125, 15)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(242, 133, 0)
        pdf.cell(70, 6, "CFS  Camlin Fine Sciences", align="R", ln=0)

    pdf.set_draw_color(255, 126, 0)
    pdf.set_line_width(0.7)
    pdf.line(15, 31, 195, 31)
    pdf.set_y(36)

    y_info = pdf.get_y()
    pdf.set_xy(15, y_info)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(242, 133, 0)
    pdf.cell(85, 5, "FORNECEDOR", ln=1)
    pdf.set_x(15)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(85, 5, pdf_safe(consultor or "Consultor CFS"), ln=1)
    y_forn = pdf.get_y()

    pdf.set_xy(105, y_info)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(242, 133, 0)
    pdf.cell(90, 5, "CLIENTE", ln=1)
    pdf.set_x(105)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(90, 5, pdf_safe(cliente or "Não especificado"), ln=1)
    pdf.set_x(105)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(80, 80, 80)
    meta = [x for x in [f"A/C: {contato}" if contato.strip() else "", f"CNPJ: {cnpj}" if cnpj.strip() else ""] if x]
    pdf.multi_cell(90, 4.5, pdf_safe(" | ".join(meta) or "-"))
    y_cli = pdf.get_y()

    pdf.set_y(max(y_forn, y_cli) + 8)

    if modo_tecnico:
        headers = ["Produto / Descrição", "Dosagem", "Qtd. (kg)", f"Preço {incoterm}", "Custo/ton", "Subtotal (US$)", "Aplicação"]
        widths = [44, 20, 20, 24, 22, 24, 26]
        aligns = ["L", "C", "R", "R", "R", "R", "L"]
    else:
        headers = ["Produto / Descrição", "Qtd. (kg)", f"Preço {incoterm}", "Subtotal (US$)", "Subtotal (BRL)", "Observação"]
        widths = [46, 22, 26, 26, 28, 32]
        aligns = ["L", "R", "R", "R", "R", "L"]

    pdf.set_fill_color(242, 133, 0)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8.0)
    for h, w, al in zip(headers, widths, aligns):
        pdf.cell(w, 8, pdf_safe(h), border=0, align=al, fill=True)
    pdf.ln()

    pdf.set_font("Helvetica", "", 8.0)
    pdf.set_text_color(30, 30, 30)
    pdf.set_draw_color(220, 225, 230)

    tot_usd = 0.0
    for idx_r, it in enumerate(itens):
        qtd = float(it.get("qtd_kg", 0.0))
        preco = float(it.get("preco_usd", 0.0))
        dose = float(it.get("dosagem", 0.0))
        sub_usd = qtd * preco
        sub_brl = sub_usd * ptax
        custo_ton = dose * preco
        tot_usd += sub_usd

        if modo_tecnico:
            vals = [
                it.get("produto", ""),
                f"{fmt_br(dose, 3)} kg/t",
                f"{fmt_br(qtd, 0)}",
                f"US$ {fmt_br(preco, 2)}",
                f"US$ {fmt_br(custo_ton, 2)}",
                f"US$ {fmt_br(sub_usd, 2)}",
                it.get("obs", "") or "-",
            ]
        else:
            vals = [
                it.get("produto", ""),
                f"{fmt_br(qtd, 0)}",
                f"US$ {fmt_br(preco, 2)}",
                f"US$ {fmt_br(sub_usd, 2)}",
                f"R$ {fmt_br(sub_brl, 2)}",
                it.get("obs", "") or "-",
            ]

        fill = idx_r % 2 == 1
        if fill:
            pdf.set_fill_color(255, 243, 224)
        for v_txt, w, al in zip(vals, widths, aligns):
            pdf.cell(w, 7.5, pdf_safe(v_txt), border="B", align=al, fill=fill)
        pdf.ln()

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_fill_color(255, 237, 213)
    if modo_tecnico:
        pdf.cell(130, 8, pdf_safe("TOTAL MENSAL ESTIMADO"), border=0, align="L", fill=True)
        pdf.cell(24, 8, pdf_safe(f"US$ {fmt_br(tot_usd, 2)}"), border=0, align="R", fill=True)
        pdf.cell(26, 8, pdf_safe(f"R$ {fmt_br(tot_usd * ptax, 2)}"), border=0, align="R", fill=True)
    else:
        pdf.cell(94, 8, pdf_safe("TOTAL MENSAL ESTIMADO"), border=0, align="L", fill=True)
        pdf.cell(26, 8, pdf_safe(f"US$ {fmt_br(tot_usd, 2)}"), border=0, align="R", fill=True)
        pdf.cell(28, 8, pdf_safe(f"R$ {fmt_br(tot_usd * ptax, 2)}"), border=0, align="R", fill=True)
        pdf.cell(32, 8, "", border=0, align="L", fill=True)
    pdf.ln(12)

    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(124, 45, 18)
    pdf.cell(0, 6, pdf_safe("Condições Comerciais"), ln=1)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(30, 30, 30)
    inc_full = f"{incoterm} - {destino}" if destino.strip() else incoterm
    pdf.cell(0, 5.5, pdf_safe(f"Incoterm: {inc_full} | Pagamento: {pagamento} | Validade: {validade_str}"), ln=1)
    if obs_gerais.strip():
        pdf.ln(2)
        pdf.multi_cell(0, 4.5, pdf_safe(f"Observações: {obs_gerais.strip()}"))

    saida = pdf.output()
    return bytes(saida) if isinstance(saida, (bytes, bytearray)) else saida.encode("latin-1")


# =============================================================================
# BLOCO 4: COMPONENTES VISUAIS, INPUTS BR (ZERO EM BRANCO) E CABEÇALHO
# (Para alterar CSS, cabeçalho ou comportamento dos inputs, edite só este bloco)
# =============================================================================
def aplicar_estilos_css() -> None:
    st.markdown(
        """
        <style>
        .cfs-header {
            background: linear-gradient(135deg, #FF7E00 0%, #FF7518 55%, #F28500 100%);
            border-radius: 14px;
            padding: 14px 20px;
            margin-bottom: 14px;
            color: #FFFFFF;
            box-shadow: 0 6px 18px rgba(255, 126, 0, 0.22);
        }
        .cfs-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-top: 4px solid #FF7E00;
            border-radius: 14px;
            padding: 18px 18px 14px 18px;
            min-height: 130px;
            box-shadow: 0 2px 8px rgba(30, 41, 59, 0.05);
            margin-bottom: 10px;
        }
        .cfs-card-ft { border-top-color: #0D9488; }
        .cfs-card-lab { border-top-color: #1E293B; }
        .cfs-card-quote { border-top-color: #D97706; }
        .cfs-card-crm { border-top-color: #2563EB; }
        .cfs-card-bi { border-top-color: #7C3AED; }
        .cfs-card-title {
            font-size: 1.1rem;
            font-weight: 800;
            color: #0F172A;
            margin-bottom: 6px;
        }
        .cfs-card-desc {
            font-size: 0.88rem;
            color: #475569;
            line-height: 1.4;
        }
        div.stButton > button[kind="primary"],
        div.stDownloadButton > button[kind="primary"] {
            background: linear-gradient(135deg, #FF7E00 0%, #F28500 100%);
            border: 1px solid #F28500;
            color: #FFFFFF;
            font-weight: 700;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _formatar_ao_sair_numero(
    txt_key: str,
    casas: int,
    minimo: float,
    vazio_inicial: bool,
    padrao_valor: float,
) -> None:
    atual_txt = str(st.session_state.get(txt_key, "") or "").strip()
    if atual_txt == "":
        st.session_state[txt_key] = "" if vazio_inicial else fmt_br(max(float(padrao_valor), minimo), casas)
        return
    padrao_calc = 0.0 if vazio_inicial else float(padrao_valor)
    val = parse_numero_br(atual_txt, padrao=padrao_calc, minimo=minimo)
    if vazio_inicial and val == 0.0:
        st.session_state[txt_key] = ""
    else:
        st.session_state[txt_key] = fmt_br(val, casas)


def input_numero_br(
    label: str,
    valor_atual: float,
    key: str,
    casas: int = 2,
    minimo: float = 0.0,
    placeholder: str = "",
    vazio_inicial: bool = True,
) -> float:
    txt_key = f"_txt_{key}"
    if txt_key not in st.session_state:
        if vazio_inicial and float(valor_atual) == 0.0:
            st.session_state[txt_key] = ""
        else:
            st.session_state[txt_key] = fmt_br(float(valor_atual), casas)
    ph = placeholder or fmt_br(0.0, casas)
    digitado = st.text_input(
        label,
        key=txt_key,
        placeholder=ph,
        on_change=_formatar_ao_sair_numero,
        args=(txt_key, casas, minimo, vazio_inicial, float(valor_atual)),
    )
    return parse_numero_br(digitado, padrao=0.0 if vazio_inicial else float(valor_atual), minimo=minimo)


def renderizar_cabecalho_cfs() -> None:
    logo_path = _resolver_arquivo(LOGO_FULL_CANDIDATES)
    c_logo, c_title = st.columns([1.4, 4.6], vertical_alignment="center")
    with c_logo:
        if logo_path:
            st.image(logo_path, width=190)
        else:
            st.markdown("<h3 style='color:#FF7E00; margin:0;'>CFS</h3>", unsafe_allow_html=True)
    with c_title:
        st.markdown(
            "<div class='cfs-header'><h2 style='margin:0; font-size:1.35rem;'>Portal Comercial &amp; Técnico CFS</h2></div>",
            unsafe_allow_html=True,
        )


def renderizar_barra_ptax() -> None:
    c1, c2, c3 = st.columns([1.8, 1.2, 3.0], vertical_alignment="bottom")
    with c1:
        st.session_state.ptax_rate = input_numero_br(
            "PTAX Venda (USD → BRL):",
            float(st.session_state.ptax_rate),
            key="global_ptax_in",
            casas=4,
            minimo=1.0,
            vazio_inicial=False,
        )
    with c2:
        if st.button("🔄 PTAX BCB", use_container_width=True):
            buscar_ptax_bcb.clear()
            val, status = buscar_ptax_bcb()
            if val:
                st.session_state.ptax_rate = val
                st.session_state["_txt_global_ptax_in"] = fmt_br(val, 4)
            st.session_state.ptax_status = status
            st.rerun()
    with c3:
        st.caption(f"Status câmbio: **{st.session_state.ptax_status}**")
    st.markdown("---")


def _render_botao_link_externo(label: str, chave_link: str, contexto: str = "main") -> None:
    url = EXTERNAL_LINKS.get(chave_link, "").strip()
    widget_key = f"ext_{chave_link}_{contexto}"
    if url:
        st.link_button(label, url, use_container_width=True, key=widget_key)
    else:
        if st.button(label, key=widget_key, use_container_width=True):
            st.warning(f"Link externo do {chave_link.upper()} ainda não configurado em EXTERNAL_LINKS.")


# =============================================================================
# BLOCO 5: TELA INICIAL (PORTAL HUB)
# (Para alterar cards da tela inicial, edite só este bloco)
# =============================================================================
def _navegar(view: str) -> None:
    st.session_state.view_ativa = view


def renderizar_portal_hub() -> None:
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown(
            "<div class='cfs-card'><div class='cfs-card-title'>🧮 Calculadoras</div>"
            "<div class='cfs-card-desc'>Fábrica de Ração, Avicultura, FFO Bovinos e FFO Suínos.</div></div>",
            unsafe_allow_html=True,
        )
        st.button("Abrir Calculadoras ➡️", type="primary", use_container_width=True, on_click=_navegar, args=("calculadoras",))

    with c2:
        st.markdown(
            "<div class='cfs-card cfs-card-ft'><div class='cfs-card-title'>📄 Consulta de FTs</div>"
            "<div class='cfs-card-desc'>Filtre por categoria, ativo e simule entrega.</div></div>",
            unsafe_allow_html=True,
        )
        st.button("Abrir Consulta de FTs ➡️", type="primary", use_container_width=True, on_click=_navegar, args=("consulta_ft",))

    with c3:
        st.markdown(
            "<div class='cfs-card cfs-card-lab'><div class='cfs-card-title'>🔬 Requisição de Análises</div>"
            "<div class='cfs-card-desc'>Formulário de solicitação de análises LabSuporte.</div></div>",
            unsafe_allow_html=True,
        )
        st.button("Abrir Requisição Lab ➡️", use_container_width=True, on_click=_navegar, args=("requisicao_lab",))

    c4, c5, c6 = st.columns(3)
    with c4:
        st.markdown(
            "<div class='cfs-card cfs-card-quote'><div class='cfs-card-title'>💼 Gerar Orçamento</div>"
            "<div class='cfs-card-desc'>Gerar proposta comercial</div></div>",
            unsafe_allow_html=True,
        )
        st.button("Abrir Gerador de Orçamento ➡️", type="primary", use_container_width=True, on_click=_navegar, args=("orcamento",))

    with c5:
        st.markdown(
            "<div class='cfs-card cfs-card-crm'><div class='cfs-card-title'>📇 CRM</div>"
            "<div class='cfs-card-desc'>Cadastro e histórico de clientes</div></div>",
            unsafe_allow_html=True,
        )
        _render_botao_link_externo("Abrir CRM ↗", "crm", "hub")

    with c6:
        st.markdown(
            "<div class='cfs-card cfs-card-bi'><div class='cfs-card-title'>📊 BI</div>"
            "<div class='cfs-card-desc'>Painel de indicadores comerciais e carteira.</div></div>",
            unsafe_allow_html=True,
        )
        _render_botao_link_externo("Abrir BI ↗", "bi", "hub")


# =============================================================================
# BLOCO 6: CALCULADORAS (FÁBRICA DE RAÇÃO, AVICULTURA, FFO BOVINOS E SUÍNOS)
# Inclui: Volumes, Cesta com Share %, Tabela de Estimativa de Consumo,
#          Resumo Executivo e Gerador Automático de Proposta PDF.
# =============================================================================
def renderizar_calculadoras() -> None:
    st.subheader("🧮 Calculadoras")
    opcoes_calc = {
        "fabrica_racao": "🏭 Fábrica de Ração",
        "avicultura": "🐔 Avicultura",
        "ffo_bovinos": "🐂 FFO Bovinos",
        "ffo_suinos": "🐷 FFO Suínos",
    }
    eco_key = st.radio(
        "Calculadora:",
        options=list(opcoes_calc.keys()),
        format_func=lambda k: opcoes_calc[k],
        horizontal=True,
        label_visibility="collapsed",
        key="calc_sub_radio",
    )

    params = st.session_state.eco_params[eco_key]
    st.markdown("#### ⚙️ Volumes & Rendimentos")

    if eco_key == "fabrica_racao":
        p1, p2, p3, p4 = st.columns(4)
        params["vol_aves"] = p1.text_input("Aves (ton/mês)", value=fmt_br(params["vol_aves"], 0), key="p_fr_aves")
        params["vol_aves"] = parse_numero_br(params["vol_aves"])
        params["vol_suinos"] = parse_numero_br(p2.text_input("Suínos (ton/mês)", value=fmt_br(params["vol_suinos"], 0), key="p_fr_sui"))
        params["vol_ruminantes"] = parse_numero_br(p3.text_input("Ruminantes (ton/mês)", value=fmt_br(params["vol_ruminantes"], 0), key="p_fr_rum"))
        params["vol_pet"] = parse_numero_br(p4.text_input("Pet (ton/mês)", value=fmt_br(params["vol_pet"], 0), key="p_fr_pet"))
    elif eco_key == "avicultura":
        p1, p2, p3, p4 = st.columns(4)
        params["aves_dia"] = parse_numero_br(p1.text_input("Abate Diário (aves/dia)", value=fmt_br(params["aves_dia"], 0), key="p_av_dia"))
        params["dias_mes"] = parse_numero_br(p2.text_input("Dias / Mês", value=fmt_br(params["dias_mes"], 0), key="p_av_dm"))
        params["consumo_ave"] = parse_numero_br(p3.text_input("Consumo Ração/Ave (kg)", value=fmt_br(params["consumo_ave"], 2), key="p_av_ca"))
        params["peso_ave"] = parse_numero_br(p4.text_input("Peso Vivo Médio (kg)", value=fmt_br(params["peso_ave"], 2), key="p_av_pa"))
        p5, p6, p7, p8 = st.columns(4)
        params["rend_mp"] = parse_numero_br(p5.text_input("Rend. MP s/ PV (%)", value=fmt_br(params["rend_mp"], 2), key="p_av_rmp"))
        params["rend_fv"] = parse_numero_br(p6.text_input("Rend. FV s/ MP (%)", value=fmt_br(params["rend_fv"], 2), key="p_av_rfv"))
        params["rend_fps"] = parse_numero_br(p7.text_input("Rend. FPS s/ MP (%)", value=fmt_br(params["rend_fps"], 2), key="p_av_rfps"))
        params["rend_oleo"] = parse_numero_br(p8.text_input("Rend. Óleo s/ MP (%)", value=fmt_br(params["rend_oleo"], 2), key="p_av_rol"))
    elif eco_key == "ffo_bovinos":
        p1, p2, p3 = st.columns(3)
        params["mp_bov"] = parse_numero_br(p1.text_input("MP Bovina (ton/mês)", value=fmt_br(params["mp_bov"], 1), key="p_bov_mp"))
        params["rend_fco"] = parse_numero_br(p2.text_input("Rend. FCO (%)", value=fmt_br(params["rend_fco"], 2), key="p_bov_fco"))
        params["rend_sebo"] = parse_numero_br(p3.text_input("Rend. Sebo (%)", value=fmt_br(params["rend_sebo"], 2), key="p_bov_sebo"))
    else:
        p1, p2, p3 = st.columns(3)
        params["mp_sui"] = parse_numero_br(p1.text_input("MP Suína (ton/mês)", value=fmt_br(params["mp_sui"], 1), key="p_sui_mp"))
        params["rend_far_sui"] = parse_numero_br(p2.text_input("Rend. Farinha (%)", value=fmt_br(params["rend_far_sui"], 2), key="p_sui_far"))
        params["rend_gord_sui"] = parse_numero_br(p3.text_input("Rend. Gordura (%)", value=fmt_br(params["rend_gord_sui"], 2), key="p_sui_gord"))

    volumes = calcular_volumes_ecossistema(eco_key, params)
    cols_v = st.columns(len(volumes))
    for i, (nome_m, val_m) in enumerate(volumes.items()):
        cols_v[i].metric(nome_m, f"{fmt_br(val_m, 1)} ton/mês")

    st.markdown("---")
    st.markdown("#### 🛒 Cesta & Faturamento (US$)")

    cesta = st.session_state.eco_cestas[eco_key]
    lista_mat = list(volumes.keys())
    remover_ids: List[int] = []
    linhas_consumo: List[Dict[str, Any]] = []
    linhas_executivo: List[Dict[str, Any]] = []
    itens_pdf_calc: List[Dict[str, Any]] = []

    tot_kg_100 = 0.0
    tot_kg_share = 0.0
    tot_usd = 0.0

    for idx, item in enumerate(cesta):
        c1, c2, c3, c4, c5, c6 = st.columns([2.0, 2.5, 1.3, 1.3, 2.0, 0.6])
        with c1:
            mat_idx = lista_mat.index(item["matriz"]) if item["matriz"] in lista_mat else 0
            item["matriz"] = st.selectbox(f"Matriz #{idx + 1}", options=lista_mat, index=mat_idx, key=f"c_{eco_key}_m_{item['id']}")
        with c2:
            p_idx = PRODUTOS_NOMES.index(item["produto"]) if item["produto"] in PRODUTOS_NOMES else 0
            item["produto"] = st.selectbox(f"Produto #{idx + 1}", options=PRODUTOS_NOMES, index=p_idx, key=f"c_{eco_key}_p_{item['id']}")
        with c3:
            item["dosagem"] = input_numero_br(f"kg/ton #{idx + 1}", float(item["dosagem"]), key=f"c_{eco_key}_d_{item['id']}", casas=3)
        with c4:
            item["preco_usd"] = input_numero_br(f"US$/kg #{idx + 1}", float(item["preco_usd"]), key=f"c_{eco_key}_pr_{item['id']}", casas=2)
        with c5:
            item["obs"] = st.text_input(f"Obs. #{idx + 1}", value=str(item.get("obs", "")), placeholder="Linha / ponto", key=f"c_{eco_key}_o_{item['id']}")
        with c6:
            st.write("")
            st.write("")
            if len(cesta) > 1 and st.button("🗑️", key=f"c_{eco_key}_del_{item['id']}", use_container_width=True):
                remover_ids.append(item["id"])

        vol_base = float(volumes.get(item["matriz"], 0.0))
        cs1, cs2 = st.columns([2.4, 3.6], vertical_alignment="center")
        with cs1:
            item["share"] = st.slider(
                f"Share % (#{idx + 1})",
                min_value=10,
                max_value=100,
                value=int(item.get("share", 100)),
                step=10,
                key=f"c_{eco_key}_sh_{item['id']}",
            )

        share_pct = int(item["share"])
        dosagem = float(item["dosagem"])
        preco_usd = float(item["preco_usd"])
        vol_share_ton = vol_base * (share_pct / 100.0)
        consumo_100_kg = vol_base * dosagem
        consumo_share_kg = vol_share_ton * dosagem
        custo_ton = dosagem * preco_usd
        rec_usd = consumo_share_kg * preco_usd

        tot_kg_100 += consumo_100_kg
        tot_kg_share += consumo_share_kg
        tot_usd += rec_usd

        entrega_info = calcular_entrega_ativos(item["produto"], dosagem)
        nota_dupla = f" *({entrega_info['nota_dupla']})*" if entrega_info["nota_dupla"] else ""

        with cs2:
            st.caption(
                f"📊 **Matriz tratada:** {fmt_br(vol_share_ton, 1)} ton (de {fmt_br(vol_base, 1)} ton = {share_pct}%) | "
                f"**Produto:** {fmt_br(consumo_share_kg, 1)} kg/mês | **Receita:** US$ {fmt_br(rec_usd, 2)}/mês  \n"
                f"🧪 **Entrega:** {entrega_info['detalhe']}{nota_dupla}"
            )
        st.markdown("---")

        linhas_consumo.append(
            {
                "Ponto": idx + 1,
                "Matriz": item["matriz"],
                "Volume Matriz (ton/mês)": fmt_br(vol_base, 1),
                "Produto": item["produto"],
                "Dosagem (kg/ton)": fmt_br(dosagem, 3),
                "Entrega": entrega_info["detalhe"],
                "Consumo 100% (kg/mês)": fmt_br(consumo_100_kg, 2),
                "Observação": item.get("obs", ""),
            }
        )

        linhas_executivo.append(
            {
                "Matriz": item["matriz"],
                "Produto": item["produto"],
                "Dosagem (kg/ton)": fmt_br(dosagem, 3),
                "Custo Trat. (US$/ton)": fmt_br(custo_ton, 2),
                "Share (%)": f"{share_pct}%",
                "Matriz Tratada (ton)": fmt_br(vol_share_ton, 1),
                "Consumo Faturado (kg/mês)": fmt_br(consumo_share_kg, 2),
                "Preço (US$/kg)": fmt_br(preco_usd, 2),
                "Faturamento Mensal (US$)": fmt_br(rec_usd, 2),
                "Faturamento Anual (US$)": fmt_br(rec_usd * 12.0, 2),
            }
        )

        itens_pdf_calc.append(
            {
                "produto": item["produto"],
                "dosagem": dosagem,
                "qtd_kg": consumo_share_kg,
                "preco_usd": preco_usd,
                "obs": str(item.get("obs", "")).strip() or item["matriz"],
            }
        )

    if remover_ids:
        st.session_state.eco_cestas[eco_key] = [it for it in cesta if it["id"] not in remover_ids]
        st.rerun()

    if st.button("➕ Adicionar Linha", key=f"add_c_{eco_key}"):
        st.session_state.eco_cestas[eco_key].append(
            {
                "id": st.session_state.eco_next_id,
                "matriz": lista_mat[0],
                "produto": PRODUTOS_NOMES[0],
                "dosagem": 0.0,
                "preco_usd": 0.0,
                "share": 100,
                "obs": "",
            }
        )
        st.session_state.eco_next_id += 1
        st.rerun()

    # Tabela de Estimativa de Consumo
    st.markdown("#### 📋 Tabela de Estimativa de Consumo")
    st.dataframe(pd.DataFrame(linhas_consumo), use_container_width=True, hide_index=True)

    # Resumo Executivo da Conta
    st.markdown("#### 💼 Resumo Executivo da Conta (US$)")
    st.dataframe(pd.DataFrame(linhas_executivo), use_container_width=True, hide_index=True)

    ptax = float(st.session_state.ptax_rate)
    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Consumo Potencial 100%", f"{fmt_br(tot_kg_100, 1)} kg/mês")
    r2.metric("Consumo Faturado (c/ Share)", f"{fmt_br(tot_kg_share, 1)} kg/mês")
    r3.metric("Faturamento Mensal (US$)", f"US$ {fmt_br(tot_usd, 2)}", delta=f"R$ {fmt_br(tot_usd * ptax, 2)}")
    r4.metric("Potencial Anual (US$)", f"US$ {fmt_br(tot_usd * 12.0, 2)}")

    # Gerar Orçamento Automático a partir da Calculadora
    st.markdown("---")
    st.markdown("#### 📄 Gerar Orçamento Automático (Calculadora)")
    gc1, gc2, gc3, gc4 = st.columns(4)
    c_cli = gc1.text_input("Cliente / Empresa:", placeholder="Ex.: Agroindustrial Brasil Ltda", key=f"c_pdf_cli_{eco_key}")
    c_cnpj = gc2.text_input("CNPJ:", placeholder="00.000.000/0001-00", key=f"c_pdf_cnpj_{eco_key}")
    c_ac = gc3.text_input("Responsável (A/C):", placeholder="Ex.: Thiago Soares", key=f"c_pdf_ac_{eco_key}")
    c_cons = gc4.text_input("Consultor CFS:", placeholder="Nome do consultor", key=f"c_pdf_cons_{eco_key}")

    gc5, gc6, gc7, gc8 = st.columns(4)
    c_inc = gc5.selectbox("Incoterm:", options=["CIF", "FOB"], key=f"c_pdf_inc_{eco_key}")
    c_dest = gc6.text_input("Destino (Cidade/UF):", placeholder="Ex.: Belo Horizonte/MG", key=f"c_pdf_dest_{eco_key}")
    c_pag = gc7.text_input("Pagamento:", value="30 dias", key=f"c_pdf_pag_{eco_key}")
    c_val = gc8.date_input("Validade:", value=date.today() + timedelta(days=30), format="DD/MM/YYYY", key=f"c_pdf_val_{eco_key}")

    modo_pdf_calc = st.radio(
        "Formato PDF:",
        options=["Comercial Enxuto", "Técnico-Comercial (+ Dosagem e Custo/ton)"],
        horizontal=True,
        key=f"c_pdf_modo_{eco_key}",
    )

    pdf_calc_bytes = gerar_pdf_proposta(
        consultor=c_cons,
        cliente=c_cli,
        cnpj=c_cnpj,
        contato=c_ac,
        incoterm=c_inc,
        destino=c_dest,
        pagamento=c_pag,
        validade_str=c_val.strftime("%d/%m/%Y"),
        obs_gerais="",
        ptax=ptax,
        itens=itens_pdf_calc,
        modo_tecnico=modo_pdf_calc.startswith("Técnico"),
    )
    nome_arq_calc = (c_cli or eco_key).strip().replace(" ", "_")
    calc_pend_key = f"calc_crm_pend_{eco_key}"
    calc_ok_key = f"calc_crm_ok_{eco_key}"
    if calc_pend_key not in st.session_state:
        st.session_state[calc_pend_key] = False
    if calc_ok_key not in st.session_state:
        st.session_state[calc_ok_key] = False

    cc1, cc2 = st.columns([2.2, 2.2])
    with cc1:
        clicou_calc_crm = st.download_button(
            "📇 Adicionar ao CRM + Baixar PDF",
            data=pdf_calc_bytes,
            file_name=f"Proposta_{eco_key}_{nome_arq_calc}_{datetime.now().strftime('%Y%m%d')}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
            key=f"dl_pdf_{eco_key}",
        )
        if clicou_calc_crm:
            st.session_state[calc_pend_key] = True
    with cc2:
        if st.session_state.get(calc_pend_key, False):
            if st.button("✅ Confirmar que foi encaminhado ao CRM", use_container_width=True, key=f"btn_confirm_crm_{eco_key}"):
                st.session_state[calc_pend_key] = False
                st.session_state[calc_ok_key] = True
                st.rerun()

    if st.session_state.get(calc_ok_key, False):
        st.success(
            f"Orçamento da calculadora (**{opcoes_calc[eco_key]}**) para **{c_cli or 'Cliente'}** "
            f"(US$ {fmt_br(tot_usd, 2)}/mês) confirmado como encaminhado ao CRM (simulação)."
        )


# =============================================================================
# BLOCO 7: CONSULTA DE FTs & SIMULADOR DE ENTREGA
# (Para alterar filtros ou simulador de FTs, edite só este bloco)
# =============================================================================
def renderizar_consulta_ft() -> None:
    st.subheader("📄 Consulta de FTs")

    fonte_ft = st.radio(
        "Fonte da Base FT:",
        options=["Base Padrão (8 Produtos)", "Planilha Google Sheets (Base_Consolidada)"],
        horizontal=True,
        key="ft_fonte_radio",
    )

    if fonte_ft.startswith("Planilha"):
        df_sheets, erro_sheets = carregar_base_consolidada_sheets()
        if erro_sheets or df_sheets is None:
            st.error(erro_sheets)
            st.info("Exibindo a **Base Padrão (8 Produtos)** como contingência.")
            df_ft = pd.DataFrame(FT_CATALOG)
        else:
            df_ft = pd.DataFrame(
                {
                    "id": df_sheets["COD_ITEM"],
                    "categoria": df_sheets["CATEGORIA_FT"].where(df_sheets["CATEGORIA_FT"] != "", df_sheets["LINHA"]),
                    "linha": df_sheets["LINHA"],
                    "produto": df_sheets["PRODUTO_FT"],
                    "estado": df_sheets["ESTADO_FISICO"],
                    "garantias": df_sheets["GARANTIAS_ATIVOS"],
                    "limite_regulatorio": df_sheets["LIMITE_REGULATORIO"],
                    "composicao": df_sheets["COMPOSICAO_FT"],
                    "ativos": [[] for _ in range(len(df_sheets))],
                }
            )
    else:
        df_ft = pd.DataFrame(FT_CATALOG)

    cats_disp = sorted(df_ft["categoria"].unique().tolist())
    ativos_disp = sorted({a for lst in df_ft["ativos"] for a in lst})

    f1, f2, f3 = st.columns(3)
    with f1:
        f_nome = st.text_input("Buscar Produto pelo Nome:", value="", placeholder="Ex.: XTENDRA, NASURE, SILOPRO...", key="ft_busca_nome").strip()
    with f2:
        f_cat = st.multiselect("Categoria / Linha:", options=cats_disp, default=[], placeholder="Selecione uma ou mais categorias...")
    with f3:
        f_atv = st.multiselect("Princípio Ativo (Match Exato):", options=ativos_disp, default=[])

    if not f_nome and not f_cat and not f_atv:
        st.info("Digite o nome do produto ou selecione ao menos uma **Categoria / Linha** ou **Princípio Ativo** acima.")
    else:
        df_view = df_ft.copy()
        if f_nome:
            df_view = df_view[df_view["produto"].str.contains(re.escape(f_nome), case=False, na=False)]
        if f_cat:
            df_view = df_view[df_view["categoria"].isin(f_cat)]
        if f_atv:
            df_view = df_view[df_view["ativos"].apply(lambda lst: all(a in lst for a in f_atv))]
        if df_view.empty:
            st.warning("Nenhum produto encontrado com os filtros selecionados.")
        else:
            cols_tab = ["categoria", "produto", "garantias"]
            col_map = {
                "categoria": "Linha / Categoria",
                "produto": "Produto",
                "garantias": "Garantias / Níveis",
            }
            for extra_c, extra_lbl in [("estado", "Estado Físico"), ("limite_regulatorio", "Limite Regulatório"), ("composicao", "Composição")]:
                if extra_c in df_view.columns:
                    cols_tab.append(extra_c)
                    col_map[extra_c] = extra_lbl

            st.dataframe(
                df_view[cols_tab].rename(columns=col_map),
                use_container_width=True,
                hide_index=True,
            )

    st.markdown("---")
    st.subheader("🧪 Simulador de Entrega")
    s1, s2, s3 = st.columns([2.5, 1.5, 3.5])
    with s1:
        prod_sel = st.selectbox("Produto CFS:", options=PRODUTOS_NOMES, key="ft_sim_p")
    with s2:
        dose_sim = input_numero_br("Dosagem (kg/ton):", 1.00, key="ft_sim_d", casas=2, vazio_inicial=False)
    with s3:
        entrega_sim = calcular_entrega_ativos(prod_sel, dose_sim)
        nota_d = f"  \n*{entrega_sim['nota_dupla']}*" if entrega_sim["nota_dupla"] else ""
        st.info(f"**{prod_sel}** ({MAPA_FT[prod_sel]['categoria']})  \n**Entrega:** {entrega_sim['detalhe']}{nota_d}")


# =============================================================================
# BLOCO 8: REQUISIÇÃO DE ANÁLISES (SBRF-PD-006)
# Inclui: Importar Solicitação (Excel preparado), Tabela de Amostras,
#          Cálculo de Estufa e Botão Enviar Solicitação (LabSuporte + Responsável).
# =============================================================================
def renderizar_requisicao_lab() -> None:
    st.subheader("🔬 Requisição de Análises (SBRF-PD-006)")

    # Slot preparado para importação futura de planilha Excel
    with st.expander("📥 Importar solicitação (Excel .xlsx / .xls)", expanded=False):
        st.file_uploader(
            "Selecione o arquivo Excel da solicitação:",
            type=["xlsx", "xls"],
            key="lab_import_excel_file",
            help="Funcionalidade preparada para leitura automática da planilha nas próximas versões.",
        )
        st.caption("Importação automática em preparação — os dados importados preencherão a tabela de amostras abaixo.")

    # Dados do solicitante para envio futuro (LabSuporte + Responsável)
    r1, r2, r3 = st.columns(3)
    resp_nome = r1.text_input("Responsável pelo Preenchimento:", placeholder="Nome completo", key="lab_resp_nome")
    resp_email = r2.text_input("E-mail do Responsável:", placeholder="responsavel@camlinfs.com", key="lab_resp_email")
    lab_cliente = r3.text_input("Cliente / Origem da Amostra:", placeholder="Nome do cliente", key="lab_cli_nome")

    m1, m2, m3 = st.columns(3)
    with m1:
        modalidade = st.selectbox("Modalidade:", options=["Pontual (T0)", "Shelf Life Convencional", "Shelf Life Acelerado (Estufa)"])
    with m2:
        intervalo = st.selectbox("Intervalo (Dias):", options=[15, 30, 60], index=1, disabled=(modalidade != "Shelf Life Convencional"))
    with m3:
        tempos = st.number_input("Qtd. de Tempos (2–8):", min_value=2, max_value=8, value=5, disabled=(modalidade == "Pontual (T0)"))

    n_tempos = 1 if modalidade == "Pontual (T0)" else int(tempos)
    eh_acelerado = modalidade == "Shelf Life Acelerado (Estufa)"

    editado = st.data_editor(
        st.session_state.lab_df,
        num_rows="dynamic",
        use_container_width=True,
        hide_index=True,
        key="lab_editor",
    )
    st.session_state.lab_df = editado

    shorts = [a["short"] for a in ANALYSES_20]
    ativas_mask = (
        editado["Descrição"].astype(str).str.strip().ne("")
        | editado["Lote"].astype(str).str.strip().ne("")
        | editado[shorts].any(axis=1)
    )
    df_ativas = editado[ativas_mask]
    qtd_amostras = len(df_ativas)

    custo_analises = 0.0
    resumo_custos = []
    for a in ANALYSES_20:
        marcadas = int(df_ativas[a["short"]].sum()) if qtd_amostras > 0 else 0
        det = marcadas * n_tempos
        sub = det * float(a["price"])
        custo_analises += sub
        if det > 0:
            resumo_custos.append({"Análise": a["name"], "Preço/Am.": f"R$ {fmt_br(a['price'], 2)}", "Determ.": det, "Subtotal": f"R$ {fmt_br(sub, 2)}"})

    unidades_estufa = sum((n_tempos - m) * qtd_amostras for m in range(1, n_tempos)) if (eh_acelerado and qtd_amostras > 0) else 0
    custo_estufa = unidades_estufa * ESTUFA_TARIFA_BRL
    total_geral = custo_analises + custo_estufa

    ptax = float(st.session_state.ptax_rate) if float(st.session_state.ptax_rate) > 0 else 1.0
    total_usd = total_geral / ptax

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Tempos Efetivos", str(n_tempos))
    k2.metric("Subtotal Análises", f"R$ {fmt_br(custo_analises, 2)}")
    k3.metric("Estufa (Am. × Mês)", f"R$ {fmt_br(custo_estufa, 2)}", delta=f"{unidades_estufa} un.")
    k4.metric("Total Final (R$)", f"R$ {fmt_br(total_geral, 2)}")
    k5.metric("Total Final (US$)", f"US$ {fmt_br(total_usd, 2)}")

    if resumo_custos:
        st.dataframe(pd.DataFrame(resumo_custos), use_container_width=True, hide_index=True)

    if st.button("📨 Enviar solicitação", type="primary", use_container_width=True, key="btn_enviar_lab"):
        if qtd_amostras == 0:
            st.warning("Preencha ao menos uma amostra antes de enviar a solicitação.")
        elif not resp_email.strip():
            st.warning("Informe o e-mail do responsável pelo preenchimento.")
        else:
            st.success(
                f"Solicitação registrada (simulação): será encaminhada automaticamente para **LabSuporte** "
                f"e **{resp_email.strip()}** ({qtd_amostras} amostra(s) | Total: R$ {fmt_br(total_geral, 2)} / US$ {fmt_br(total_usd, 2)})."
            )


# =============================================================================
# BLOCO 9: GERAR ORÇAMENTO INDEPENDENTE
# Inclui: Montagem direta sem calculadora + "Adicionar ao CRM + Baixar PDF"
#          e confirmação simulada de envio ao CRM.
# =============================================================================
def renderizar_gerar_orcamento() -> None:
    st.subheader("💼 Gerar Orçamento")
    c1, c2, c3, c4 = st.columns(4)
    cli_nome = c1.text_input("Cliente / Empresa:", placeholder="Ex.: Agroindustrial Brasil Ltda", key="q_cli")
    cli_cnpj = c2.text_input("CNPJ:", placeholder="00.000.000/0001-00", key="q_cnpj")
    cli_ac = c3.text_input("Responsável (A/C):", placeholder="Ex.: Thiago Soares", key="q_ac")
    cons_nome = c4.text_input("Consultor CFS:", placeholder="Nome do consultor", key="q_cons")

    c5, c6, c7, c8 = st.columns(4)
    incoterm = c5.selectbox("Incoterm:", options=["CIF", "FOB"], key="q_inc")
    destino = c6.text_input("Destino (Cidade/UF):", placeholder="Ex.: Belo Horizonte/MG", key="q_dest")
    pagamento = c7.text_input("Pagamento:", value="30 dias", key="q_pag")
    validade = c8.date_input("Validade:", value=date.today() + timedelta(days=30), format="DD/MM/YYYY", key="q_val")

    obs_gerais = st.text_input("Observações Gerais:", placeholder="Ex.: Faturamento em BRL pela PTAX venda do dia anterior.", key="q_obs")

    st.markdown("---")
    remover: List[int] = []
    for idx, it in enumerate(st.session_state.quote_itens):
        q1, q2, q3, q4, q5 = st.columns([2.6, 1.4, 1.4, 2.2, 0.6])
        p_idx = PRODUTOS_NOMES.index(it["produto"]) if it["produto"] in PRODUTOS_NOMES else 0
        it["produto"] = q1.selectbox(f"Produto #{idx + 1}", options=PRODUTOS_NOMES, index=p_idx, key=f"qi_p_{it['id']}")
        it["qtd_kg"] = input_numero_br(f"Qtd. (kg) #{idx + 1}", float(it["qtd_kg"]), key=f"qi_q_{it['id']}", casas=0)
        it["preco_usd"] = input_numero_br(f"US$/kg #{idx + 1}", float(it["preco_usd"]), key=f"qi_pr_{it['id']}", casas=2)
        it["obs"] = q4.text_input(f"Obs. #{idx + 1}", value=str(it.get("obs", "")), placeholder="Embalagem / aplicação", key=f"qi_o_{it['id']}")
        with q5:
            st.write("")
            st.write("")
            if len(st.session_state.quote_itens) > 1 and st.button("🗑️", key=f"qi_del_{it['id']}", use_container_width=True):
                remover.append(it["id"])

    if remover:
        st.session_state.quote_itens = [x for x in st.session_state.quote_itens if x["id"] not in remover]
        st.rerun()

    if st.button("➕ Adicionar Produto", key="q_add_btn"):
        st.session_state.quote_itens.append(
            {"id": st.session_state.quote_next_id, "produto": PRODUTOS_NOMES[0], "qtd_kg": 0.0, "preco_usd": 0.0, "obs": ""}
        )
        st.session_state.quote_next_id += 1
        st.rerun()

    ptax = float(st.session_state.ptax_rate)
    tot_usd = sum(float(x["qtd_kg"]) * float(x["preco_usd"]) for x in st.session_state.quote_itens)
    m1, m2 = st.columns(2)
    m1.metric("Total Mensal (US$)", f"US$ {fmt_br(tot_usd, 2)}")
    m2.metric("Total Mensal (BRL PTAX)", f"R$ {fmt_br(tot_usd * ptax, 2)}")

    pdf_bytes = gerar_pdf_proposta(
        consultor=cons_nome,
        cliente=cli_nome,
        cnpj=cli_cnpj,
        contato=cli_ac,
        incoterm=incoterm,
        destino=destino,
        pagamento=pagamento,
        validade_str=validade.strftime("%d/%m/%Y"),
        obs_gerais=obs_gerais,
        ptax=ptax,
        itens=st.session_state.quote_itens,
        modo_tecnico=False,
    )
    nome_arq = (cli_nome or "cliente").strip().replace(" ", "_")

    col_crm_pdf, col_confirm_crm = st.columns([2.2, 2.2])
    with col_crm_pdf:
        clicou_crm_pdf = st.download_button(
            "📇 Adicionar ao CRM + Baixar PDF",
            data=pdf_bytes,
            file_name=f"Proposta_CFS_{nome_arq}_{datetime.now().strftime('%Y%m%d')}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
            key="btn_crm_baixar_pdf",
        )
        if clicou_crm_pdf:
            st.session_state.crm_pendente_confirmacao = True

    with col_confirm_crm:
        if st.session_state.get("crm_pendente_confirmacao", False):
            if st.button("✅ Confirmar que foi encaminhado ao CRM", use_container_width=True, key="btn_confirm_crm"):
                st.session_state.crm_pendente_confirmacao = False
                st.session_state.crm_enviado_ok = True
                st.rerun()

    if st.session_state.get("crm_enviado_ok", False):
        st.success(
            f"Orçamento para **{cli_nome or 'Cliente'}** (US$ {fmt_br(tot_usd, 2)}/mês) "
            "confirmado como encaminhado ao CRM (simulação)."
        )


# =============================================================================
# BLOCO 10: INICIALIZAÇÃO DE SESSÃO, AUTENTICAÇÃO E ROTEADOR PRINCIPAL
# =============================================================================
def inicializar_sessao() -> None:
    if "view_ativa" not in st.session_state:
        st.session_state.view_ativa = "portal"
    if "ptax_rate" not in st.session_state:
        val, status = buscar_ptax_bcb()
        st.session_state.ptax_rate = val if val else 5.75
        st.session_state.ptax_status = status
    if "ptax_status" not in st.session_state:
        st.session_state.ptax_status = "Manual"
    if "crm_pendente_confirmacao" not in st.session_state:
        st.session_state.crm_pendente_confirmacao = False
    if "crm_enviado_ok" not in st.session_state:
        st.session_state.crm_enviado_ok = False

    if "eco_params" not in st.session_state:
        st.session_state.eco_params = {
            "fabrica_racao": {"vol_aves": 2000.0, "vol_suinos": 2500.0, "vol_ruminantes": 1500.0, "vol_pet": 800.0},
            "avicultura": {
                "aves_dia": 50000.0,
                "dias_mes": 25.0,
                "consumo_ave": 5.0,
                "peso_ave": 3.0,
                "rend_mp": 30.0,
                "rend_fv": 25.0,
                "rend_fps": 10.0,
                "rend_oleo": 12.67,
            },
            "ffo_bovinos": {"mp_bov": 3500.0, "rend_fco": 26.0, "rend_sebo": 14.0},
            "ffo_suinos": {"mp_sui": 2800.0, "rend_far_sui": 24.0, "rend_gord_sui": 15.0},
        }

    if "eco_cestas" not in st.session_state:
        st.session_state.eco_cestas = {
            "fabrica_racao": [
                {"id": 1, "matriz": "Aves", "produto": PRODUTOS_NOMES[0], "dosagem": 0.400, "preco_usd": 14.50, "share": 100, "obs": ""},
                {"id": 2, "matriz": "Suínos", "produto": PRODUTOS_NOMES[2], "dosagem": 2.000, "preco_usd": 3.85, "share": 100, "obs": ""},
            ],
            "avicultura": [
                {"id": 3, "matriz": "Farinha de Vísceras (FV)", "produto": PRODUTOS_NOMES[0], "dosagem": 0.500, "preco_usd": 15.00, "share": 100, "obs": ""},
                {"id": 4, "matriz": "Óleo de Frango", "produto": PRODUTOS_NOMES[1], "dosagem": 1.000, "preco_usd": 18.00, "share": 100, "obs": ""},
            ],
            "ffo_bovinos": [
                {"id": 5, "matriz": "Farinha de Carne e Ossos (FCO)", "produto": PRODUTOS_NOMES[0], "dosagem": 0.600, "preco_usd": 12.50, "share": 100, "obs": ""},
            ],
            "ffo_suinos": [
                {"id": 6, "matriz": "Farinha Suína", "produto": PRODUTOS_NOMES[0], "dosagem": 0.550, "preco_usd": 12.90, "share": 100, "obs": ""},
            ],
        }
    if "eco_next_id" not in st.session_state:
        st.session_state.eco_next_id = 20

    if "lab_df" not in st.session_state:
        cols_base = ["Matriz", "Descrição", "Lote", "Produto CFS", "Dosagem"] + [a["short"] for a in ANALYSES_20]
        linhas = []
        for _ in range(5):
            row = {"Matriz": "Farinha / Ração", "Descrição": "", "Lote": "", "Produto CFS": "", "Dosagem": ""}
            for a in ANALYSES_20:
                row[a["short"]] = False
            linhas.append(row)
        st.session_state.lab_df = pd.DataFrame(linhas, columns=cols_base)

    if "quote_itens" not in st.session_state:
        st.session_state.quote_itens = [
            {"id": 1, "produto": PRODUTOS_NOMES[0], "qtd_kg": 1000.0, "preco_usd": 15.00, "obs": ""},
        ]
    if "quote_next_id" not in st.session_state:
        st.session_state.quote_next_id = 2


def obter_senha_app() -> str:
    try:
        return str(st.secrets.get("APP_PASSWORD", "cfs2026"))
    except Exception:
        return "cfs2026"


def autenticar_usuario() -> bool:
    if "autenticado" not in st.session_state:
        st.session_state.autenticado = False
    if st.session_state.autenticado:
        return True

    st.title("🔒 Autenticação Restrita")
    st.markdown("Insira a senha de acesso para utilizar o Portal Comercial CFS.")
    senha_digitada = st.text_input("Senha de Acesso:", type="password")
    if st.button("Entrar", type="primary"):
        if hmac.compare_digest(senha_digitada, obter_senha_app()):
            st.session_state.autenticado = True
            st.rerun()
        else:
            st.error("Senha incorreta. Verifique e tente novamente.")
    return False


def main() -> None:
    aplicar_estilos_css()
    renderizar_cabecalho_cfs()

    if not autenticar_usuario():
        return

    inicializar_sessao()

    with st.sidebar:
        st.header("🌐 Portal CFS")
        nav_opts = {
            "portal": "🏠 Início",
            "calculadoras": "🧮 Calculadoras",
            "consulta_ft": "📄 Consulta de FTs",
            "requisicao_lab": "🔬 Requisição de Análises",
            "orcamento": "💼 Gerar Orçamento",
        }
        chaves = list(nav_opts.keys())
        idx_atual = chaves.index(st.session_state.view_ativa) if st.session_state.view_ativa in chaves else 0
        sel = st.radio("Navegação:", options=chaves, format_func=lambda k: nav_opts[k], index=idx_atual, label_visibility="collapsed")
        if sel != st.session_state.view_ativa:
            st.session_state.view_ativa = sel
            st.rerun()

        st.markdown("---")
        _render_botao_link_externo("📇 CRM ↗", "crm", "sidebar")
        _render_botao_link_externo("📊 BI ↗", "bi", "sidebar")

    renderizar_barra_ptax()

    if st.session_state.view_ativa != "portal":
        if st.button("⬅️ Voltar ao Início"):
            st.session_state.view_ativa = "portal"
            st.rerun()

    if st.session_state.view_ativa == "portal":
        renderizar_portal_hub()
    elif st.session_state.view_ativa == "calculadoras":
        renderizar_calculadoras()
    elif st.session_state.view_ativa == "consulta_ft":
        renderizar_consulta_ft()
    elif st.session_state.view_ativa == "requisicao_lab":
        renderizar_requisicao_lab()
    elif st.session_state.view_ativa == "orcamento":
        renderizar_gerar_orcamento()


if __name__ == "__main__":
    main()