"""
CFS do Brasil — Consulta de Fichas Técnicas (FT) & Simulador de Dosagem
=======================================================================
Arquitetura em blocos independentes:
  BLOCO 1: Configurações, constantes, paleta CFS e utilitários de formatação BR
  BLOCO 2: Autenticação (st.secrets["APP_PASSWORD"] com fallback seguro)
  BLOCO 3: Camada de Dados Online (Google Sheets via CSV read-only + fallback Excel)
  BLOCO 4: Domínio e Regras de Negócio (filtros, dupla declaração, cálculos e alertas regulatórios)
  BLOCO 5: Camada de Apresentação / UI (Consulta de FTs, Simulador de Bancada e Comparador 2 Produtos)
"""

from __future__ import annotations

import hmac
import html
import io
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote
from urllib.request import Request, urlopen

import pandas as pd
import streamlit as st

# =============================================================================
# BLOCO 1: CONFIGURAÇÃO, IDENTIDADE VISUAL CFS E FORMATAÇÃO BR
# =============================================================================

APP_TITLE: str = "CFS | Consulta de Fichas Técnicas (Feed)"
DEFAULT_SHEET_ID: str = ""  # Opcional: cole aqui o ID ou link do Google Sheets caso não use st.secrets
ABA_PRODUTOS: str = "Base_Consolidada"
ABA_GARANTIAS: str = "Garantias_Ativos"
DEFAULT_EXCEL_PATH: str = "Tabela_COD_ITEM_Consolidada_Final.xlsx"

CFS_ORANGE: str = "#FF7E00"
CFS_ORANGE_DARK: str = "#E06600"
CFS_BG_SOFT: str = "#FFF7E6"
CFS_SLATE: str = "#1E293B"
CFS_MUTED: str = "#64748B"

# Ordenação comercial oficial das categorias
CATEGORY_ORDER: List[str] = [
    "AnOx Tradicionais",
    "AnOx Naturais",
    "Novamold",
    "Salplus",
    "Dresbond",
    "Outros",
]

# Pares de dupla declaração (sal/polímero vs. ácido/equivalente) para evitar dupla contagem
DUAL_DECLARATION_SECONDARY: Dict[str, str] = {
    "Propionato de Cálcio": "Ácido Propiônico",
    "Formiato de Cálcio": "Ácido Fórmico",
    "Propionato de Amônio": "Ácido Propiônico",
    "Polimetilcarbamida": "Nitrogênio Total",
}


def format_br_number(value: Optional[float], decimals: int = 2) -> str:
    """Formata número no padrão brasileiro ('.' milhar, ',' decimal)."""
    if value is None or pd.isna(value):
        return "-"
    formatted = f"{float(value):,.{decimals}f}"
    return formatted.replace(",", "X").replace(".", ",").replace("X", ".")


def format_br_compact(value: Optional[float], max_decimals: int = 2) -> str:
    """Formata número BR removendo zeros desnecessários à direita."""
    if value is None or pd.isna(value):
        return "-"
    val = float(value)
    if val >= 1e6:
        exp = 0
        mant = val
        while mant >= 10:
            mant /= 10.0
            exp += 1
        mant_str = format_br_number(mant, 2).rstrip("0").rstrip(",")
        return f"{mant_str} × 10^{exp}"
    s = format_br_number(val, max_decimals)
    if "," in s:
        s = s.rstrip("0").rstrip(",")
    return s


def parse_sheet_number(value: object) -> Optional[float]:
    """Converte número vindo do Google Sheets (locale PT-BR ou EN-US, incluindo notação científica)."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace(" ", "")
    if not s:
        return None
    # Notação científica com vírgula (ex.: '3,0E+10')
    if re.match(r"^-?\d+(?:,\d+)?[eE][+-]?\d+$", s):
        s = s.replace(",", ".")
    elif "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif re.match(r"^\d{1,3}(?:\.\d{3})+$", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def parse_br_float(raw_text: str, default: Optional[float] = None) -> Tuple[Optional[float], Optional[str]]:
    """
    Converte entrada numérica em padrão brasileiro (ex.: '1,50', '1.250,5', '0.5') para float.
    Retorna (valor, mensagem_erro).
    """
    if raw_text is None:
        return default, "Informe um valor numérico."
    cleaned = raw_text.strip().replace(" ", "")
    if not cleaned:
        return default, "Campo vazio. Digite a dosagem em kg/ton (ex.: 1,00)."

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            normalized = cleaned.replace(".", "").replace(",", ".")
        else:
            normalized = cleaned.replace(",", "")
    elif "," in cleaned:
        normalized = cleaned.replace(",", ".")
    else:
        normalized = cleaned

    if not re.match(r"^-?\d+(?:\.\d+)?$", normalized):
        return None, "Valor inválido. Use apenas números (ex.: 1,00 ou 0,50)."

    val = float(normalized)
    if val < 0:
        return None, "A dosagem não pode ser negativa."
    if val > 1000:
        return None, "Dosagem acima de 1.000 kg/ton (100%). Verifique a unidade."
    return val, None


def extract_sheet_id(raw_value: str) -> str:
    """Extrai o SHEET_ID de uma URL completa do Google Sheets ou retorna o próprio ID limpo."""
    raw = str(raw_value or "").strip()
    if not raw:
        return ""
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", raw)
    return match.group(1) if match else raw


def build_gsheet_csv_url(sheet_id: str, sheet_name: str) -> str:
    """Monta a URL oficial de exportação CSV somente leitura do Google Sheets."""
    return (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}"
        f"/gviz/tq?tqx=out:csv&sheet={quote(sheet_name)}"
    )


def find_logo_path(filename: str) -> Optional[str]:
    """Localiza o logotipo na pasta atual ou em assets/."""
    for candidate in (Path(filename), Path("assets") / filename):
        if candidate.is_file():
            return str(candidate)
    return None


def inject_cfs_css() -> None:
    """Aplica identidade visual CFS e ajustes de layout responsivo."""
    st.markdown(
        f"""
        <style>
        .stApp {{
            color: {CFS_SLATE};
        }}
        .cfs-header {{
            background: linear-gradient(135deg, {CFS_SLATE} 0%, #27374D 100%);
            border-left: 6px solid {CFS_ORANGE};
            border-radius: 10px;
            padding: 16px 20px;
            color: #FFFFFF;
            margin-bottom: 16px;
        }}
        .cfs-header h1 {{
            margin: 0;
            font-size: 1.45rem;
            font-weight: 700;
            color: #FFFFFF;
        }}
        .cfs-header p {{
            margin: 4px 0 0 0;
            font-size: 0.9rem;
            color: #CBD5E1;
        }}
        .cfs-sku-badge {{
            display: inline-block;
            background-color: {CFS_BG_SOFT};
            color: {CFS_ORANGE_DARK};
            border: 1px solid {CFS_ORANGE};
            border-radius: 6px;
            padding: 2px 9px;
            font-weight: 700;
            font-size: 0.85rem;
            font-family: monospace;
        }}
        .cfs-cat-badge {{
            display: inline-block;
            background-color: #EFF6FF;
            color: #1E40AF;
            border: 1px solid #BFDBFE;
            border-radius: 6px;
            padding: 2px 9px;
            font-weight: 600;
            font-size: 0.82rem;
            margin-left: 6px;
        }}
        .cfs-state-badge {{
            display: inline-block;
            background-color: #F1F5F9;
            color: #334155;
            border: 1px solid #CBD5E1;
            border-radius: 6px;
            padding: 2px 9px;
            font-weight: 600;
            font-size: 0.82rem;
            margin-left: 6px;
        }}
        .cfs-card {{
            border: 1px solid #E2E8F0;
            border-top: 4px solid {CFS_ORANGE};
            border-radius: 10px;
            padding: 16px 18px;
            background-color: #FFFFFF;
            margin-bottom: 14px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
        }}
        .cfs-muted {{
            color: {CFS_MUTED};
            font-size: 0.85rem;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# =============================================================================
# BLOCO 2: CONTROLE DE ACESSO (SENHA VIA SECRETS)
# =============================================================================

def get_configured_password() -> str:
    """Lê a senha de st.secrets['APP_PASSWORD'] com fallback padrão 'cfs2026'."""
    try:
        secret_pwd = st.secrets.get("APP_PASSWORD", "")
        if secret_pwd:
            return str(secret_pwd)
    except Exception:
        pass
    return os.environ.get("APP_PASSWORD", "cfs2026")


def get_configured_sheet_id() -> str:
    """Lê o SHEET_ID (ou link) de st.secrets['SHEET_ID'], variável de ambiente ou constante padrão."""
    try:
        secret_sid = st.secrets.get("SHEET_ID", "")
        if secret_sid:
            return extract_sheet_id(str(secret_sid))
    except Exception:
        pass
    env_sid = os.environ.get("SHEET_ID", "")
    if env_sid:
        return extract_sheet_id(env_sid)
    return extract_sheet_id(DEFAULT_SHEET_ID)


def require_authentication() -> None:
    """Exibe tela de login protegida por senha antes de liberar os dados."""
    if st.session_state.get("authenticated", False):
        return

    col_left, col_center, col_right = st.columns([1, 1.4, 1])
    with col_center:
        logo = find_logo_path("logo_cfs.jpg")
        if logo:
            st.image(logo, width=180)
        st.markdown(
            """
            <div class="cfs-header">
                <h1>CFS | Consulta de Fichas Técnicas</h1>
                <p>Acesso restrito — Portfólio Feed (Base Online)</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.form("cfs_login_form", clear_on_submit=False):
            pwd_input = st.text_input(
                "Senha de acesso",
                type="password",
                placeholder="Digite a senha corporativa",
            )
            submitted = st.form_submit_button("Entrar", type="primary", use_container_width=True)

        if submitted:
            expected = get_configured_password()
            if hmac.compare_digest(pwd_input.strip(), expected):
                st.session_state["authenticated"] = True
                st.rerun()
            else:
                st.error("Senha incorreta. Tente novamente ou solicite acesso ao administrador.")
    st.stop()


# =============================================================================
# BLOCO 3: CAMADA DE DADOS (GOOGLE SHEETS ONLINE + FALLBACK EXCEL)
# =============================================================================

def validate_and_normalize_tables(
    df_prod: pd.DataFrame, df_gar: pd.DataFrame
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Valida schema, limpa nulos e padroniza colunas da planilha consolidada."""
    prod = df_prod.copy()
    gar = df_gar.copy()

    prod.columns = [str(c).strip() for c in prod.columns]
    gar.columns = [str(c).strip() for c in gar.columns]

    req_prod_cols = {
        "COD_ITEM",
        "LINHA",
        "PRODUTO_FT",
        "CATEGORIA_FT",
        "ESTADO_FISICO",
        "GARANTIAS_ATIVOS",
        "LIMITE_REGULATORIO",
        "COMPOSICAO_FT",
    }
    req_gar_cols = {
        "COD_ITEM",
        "ativo_padronizado",
        "operador",
        "valor_numerico",
        "unidade",
    }

    missing_p = req_prod_cols - set(prod.columns)
    missing_g = req_gar_cols - set(gar.columns)
    if missing_p:
        raise ValueError(f"Colunas obrigatórias ausentes em '{ABA_PRODUTOS}': {sorted(missing_p)}")
    if missing_g:
        raise ValueError(f"Colunas obrigatórias ausentes em '{ABA_GARANTIAS}': {sorted(missing_g)}")

    str_cols_p = [
        "COD_ITEM",
        "LINHA",
        "CODIGO_ESP",
        "PRODUTO_PDF",
        "DESC_ITEM_APLICACAO",
        "ID_PRODUTO_FT",
        "CATEGORIA_FT",
        "PRODUTO_FT",
        "ESTADO_FISICO",
        "GARANTIAS_ATIVOS",
        "LIMITE_REGULATORIO",
        "COMPOSICAO_FT",
        "OBSERVACAO",
    ]
    for c in str_cols_p:
        if c in prod.columns:
            prod[c] = prod[c].fillna("").astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
        else:
            prod[c] = ""

    prod = prod[prod["COD_ITEM"] != ""].drop_duplicates(subset=["COD_ITEM"]).reset_index(drop=True)

    gar["COD_ITEM"] = gar["COD_ITEM"].fillna("").astype(str).str.strip()
    gar["ativo_padronizado"] = gar["ativo_padronizado"].fillna("").astype(str).str.strip()
    gar["operador"] = gar["operador"].fillna("Mín.").astype(str).str.strip()
    gar["unidade"] = gar["unidade"].fillna("%").astype(str).str.strip()
    gar["valor_numerico"] = gar["valor_numerico"].apply(parse_sheet_number)
    gar = gar[
        (gar["COD_ITEM"] != "")
        & (gar["ativo_padronizado"] != "")
        & (gar["valor_numerico"].notna())
    ].reset_index(drop=True)

    # Ordenação comercial das categorias
    cat_rank = {c: idx for idx, c in enumerate(CATEGORY_ORDER)}
    prod["_cat_order"] = prod["CATEGORIA_FT"].map(lambda x: cat_rank.get(x, 99))
    prod = prod.sort_values(["_cat_order", "PRODUTO_FT"]).drop(columns=["_cat_order"]).reset_index(drop=True)

    return prod, gar


def _download_xlsx_from_drive(file_id: str) -> bytes:
    """Baixa arquivo .xlsx hospedado no Google Drive / Sheets (somente leitura)."""
    urls = (
        f"https://docs.google.com/spreadsheets/d/{file_id}/export?format=xlsx",
        f"https://drive.google.com/uc?export=download&id={file_id}",
    )
    last_err: Optional[Exception] = None
    for url in urls:
        try:
            req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(req, timeout=20) as resp:
                data = resp.read()
            # Arquivos .xlsx começam com assinatura ZIP ('PK')
            if data[:2] == b"PK":
                return data
        except Exception as exc:
            last_err = exc
    raise ValueError(
        f"Não foi possível baixar o arquivo .xlsx online (último erro: {last_err})."
    )


@st.cache_data(ttl=300, show_spinner="Sincronizando base online (Google Sheets / Drive)...")
def load_from_google_sheets(sheet_id: str) -> Tuple[pd.DataFrame, pd.DataFrame, str]:
    """
    Lê as abas Base_Consolidada e Garantias_Ativos online:
      1) Tenta Google Sheets nativo via CSV read-only (/gviz/tq?tqx=out:csv).
      2) Se o arquivo estiver salvo como .xlsx no Drive, baixa o .xlsx diretamente e lê via openpyxl.
    """
    csv_err: Optional[Exception] = None
    try:
        url_prod = build_gsheet_csv_url(sheet_id, ABA_PRODUTOS)
        url_gar = build_gsheet_csv_url(sheet_id, ABA_GARANTIAS)
        df_prod = pd.read_csv(url_prod, dtype={"COD_ITEM": str})
        df_gar = pd.read_csv(url_gar, dtype={"COD_ITEM": str})
        prod, gar = validate_and_normalize_tables(df_prod, df_gar)
        sync_time = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        return prod, gar, sync_time
    except Exception as exc:
        csv_err = exc

    try:
        xlsx_bytes = _download_xlsx_from_drive(sheet_id)
        xls = pd.ExcelFile(io.BytesIO(xlsx_bytes), engine="openpyxl")
        for sh in (ABA_PRODUTOS, ABA_GARANTIAS):
            if sh not in xls.sheet_names:
                raise ValueError(
                    f"Aba '{sh}' não encontrada na planilha online. Abas encontradas: {xls.sheet_names}"
                )
        df_prod = pd.read_excel(xls, sheet_name=ABA_PRODUTOS, dtype={"COD_ITEM": str})
        df_gar = pd.read_excel(xls, sheet_name=ABA_GARANTIAS, dtype={"COD_ITEM": str})
        prod, gar = validate_and_normalize_tables(df_prod, df_gar)
        sync_time = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        return prod, gar, sync_time
    except Exception as xlsx_err:
        raise ValueError(
            f"Falha ao ler como Google Sheets ({csv_err}) e como .xlsx no Drive ({xlsx_err})."
        )


@st.cache_data(show_spinner=False)
def load_excel_from_path(filepath: str) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Fallback: lê a planilha Excel local caso nenhum Google Sheets esteja configurado."""
    xls = pd.ExcelFile(filepath)
    for sh in (ABA_PRODUTOS, ABA_GARANTIAS):
        if sh not in xls.sheet_names:
            raise ValueError(f"Aba '{sh}' não encontrada em '{filepath}'. Abas disponíveis: {xls.sheet_names}")
    df_prod = pd.read_excel(xls, sheet_name=ABA_PRODUTOS, dtype={"COD_ITEM": str})
    df_gar = pd.read_excel(xls, sheet_name=ABA_GARANTIAS, dtype={"COD_ITEM": str})
    return validate_and_normalize_tables(df_prod, df_gar)


# =============================================================================
# BLOCO 4: DOMÍNIO — FILTROS, CÁLCULOS DE DOSAGEM E ALERTAS REGULATÓRIOS
# =============================================================================

def filter_products(
    df_prod: pd.DataFrame,
    df_gar: pd.DataFrame,
    search_query: str,
    selected_categories: List[str],
    selected_states: List[str],
    selected_actives: List[str],
    exact_active_match: bool = True,
) -> pd.DataFrame:
    """Aplica filtros combinados de texto (Nome, SKU X.XX.XXX, Código ESP), categoria, estado físico e ativos."""
    filtered = df_prod.copy()

    if search_query.strip():
        q = search_query.strip().lower()
        mask_txt = (
            filtered["PRODUTO_FT"].str.lower().str.contains(q, regex=False)
            | filtered["COD_ITEM"].str.lower().str.contains(q, regex=False)
            | filtered["CODIGO_ESP"].str.lower().str.contains(q, regex=False)
            | filtered["LINHA"].str.lower().str.contains(q, regex=False)
        )
        filtered = filtered[mask_txt]

    if selected_categories:
        filtered = filtered[filtered["CATEGORIA_FT"].isin(selected_categories)]

    if selected_states:
        filtered = filtered[filtered["ESTADO_FISICO"].isin(selected_states)]

    if selected_actives:
        target_set = set(selected_actives)
        actives_by_sku = df_gar.groupby("COD_ITEM")["ativo_padronizado"].apply(set).to_dict()
        if exact_active_match:
            valid_skus = [sku for sku, aset in actives_by_sku.items() if aset == target_set]
        else:
            valid_skus = [sku for sku, aset in actives_by_sku.items() if target_set.issubset(aset)]
        filtered = filtered[filtered["COD_ITEM"].isin(valid_skus)]

    return filtered.reset_index(drop=True)


def get_product_guarantees(df_gar: pd.DataFrame, cod_item: str) -> pd.DataFrame:
    """Retorna as garantias de um produto específico com sinalização de dupla declaração."""
    sub = df_gar[df_gar["COD_ITEM"] == cod_item].copy().reset_index(drop=True)
    if sub.empty:
        return sub

    actives_present = set(sub["ativo_padronizado"].tolist())
    dual_notes: List[str] = []
    for _, row in sub.iterrows():
        ativo = row["ativo_padronizado"]
        is_secondary = any(
            primary in actives_present and sec == ativo
            for primary, sec in DUAL_DECLARATION_SECONDARY.items()
        )
        dual_notes.append("Equivalente (dupla declaração)" if is_secondary else "Principal")
    sub["tipo_declaracao"] = dual_notes
    return sub


def calculate_dosage_delivery(
    guarantees: pd.DataFrame, dose_kg_ton: float
) -> pd.DataFrame:
    """
    Calcula o aporte de cada princípio ativo na ração/dieta final para a dosagem em kg/ton:
      - '%'     -> ppm (mg/kg na dieta) = valor_numerico * 10 * dose_kg_ton
      - 'mg/kg' -> ppm (mg/kg na dieta) = (valor_numerico * dose_kg_ton) / 1000
      - 'UFC/g' -> UFC/g na dieta       = (valor_numerico * dose_kg_ton) / 1000
    """
    rows = []
    for _, r in guarantees.iterrows():
        val = float(r["valor_numerico"])
        unit = str(r["unidade"]).strip()
        if unit == "%":
            delivered = val * 10.0 * dose_kg_ton
            out_unit = "ppm (mg/kg)"
        elif unit == "mg/kg":
            delivered = (val * dose_kg_ton) / 1000.0
            out_unit = "ppm (mg/kg)"
        elif unit == "UFC/g":
            delivered = (val * dose_kg_ton) / 1000.0
            out_unit = "UFC/g na dieta"
        else:
            delivered = (val * dose_kg_ton) / 1000.0
            out_unit = unit

        rows.append(
            {
                "ativo_padronizado": r["ativo_padronizado"],
                "operador": r["operador"],
                "garantia_num": val,
                "unidade_garantia": unit,
                "garantia_fmt": f"{r['operador']} {format_br_compact(val)} {unit}".replace(" %", "%"),
                "aporte_num": delivered,
                "unidade_aporte": out_unit,
                "aporte_fmt": f"{format_br_compact(delivered)} {out_unit}",
                "tipo_declaracao": r.get("tipo_declaracao", "Principal"),
            }
        )
    return pd.DataFrame(rows)


def evaluate_regulatory_alerts(
    delivery_df: pd.DataFrame, limite_texto: str, cod_item: str
) -> Tuple[List[Dict[str, str]], Optional[float]]:
    """Avalia alertas regulatórios automáticos e calcula a dosagem máxima legal (kg/ton)."""
    alerts: List[Dict[str, str]] = []
    max_legal_doses: List[float] = []

    if delivery_df.empty:
        return alerts, None

    if cod_item == "1.08.004" or "proibido para alimentação de gatos" in limite_texto.lower():
        alerts.append(
            {
                "level": "warning",
                "message": "Restrição de espécie: produto PROIBIDO para alimentação de gatos.",
            }
        )

    ppm_map: Dict[str, float] = {}
    pct_map: Dict[str, float] = {}
    for _, r in delivery_df.iterrows():
        if r["unidade_garantia"] == "%":
            ppm_map[r["ativo_padronizado"]] = float(r["aporte_num"])
            pct_map[r["ativo_padronizado"]] = float(r["garantia_num"])

    # 1. BHA + BHT + Etoxiquim (máx. 150 mg/kg na dieta total)
    regulated_150_keys = [k for k in ("BHA", "BHT", "Etoxiquim") if k in ppm_map]
    if regulated_150_keys:
        total_150_ppm = sum(ppm_map[k] for k in regulated_150_keys)
        total_150_pct = sum(pct_map[k] for k in regulated_150_keys)
        max_dose_150 = 150.0 / (total_150_pct * 10.0) if total_150_pct > 0 else 0.0
        if total_150_pct > 0:
            max_legal_doses.append(max_dose_150)
        label_150 = " + ".join(regulated_150_keys)
        if total_150_ppm > 150.0 + 1e-9:
            alerts.append(
                {
                    "level": "error",
                    "message": (
                        f"LIMITE REGULATÓRIO EXCEDIDO ({label_150}): aporte de "
                        f"{format_br_number(total_150_ppm)} ppm ultrapassa o máximo legal de 150,00 ppm na dieta total "
                        f"(dosagem máx. legal: {format_br_number(max_dose_150, 3)} kg/ton)."
                    ),
                }
            )
        else:
            alerts.append(
                {
                    "level": "success",
                    "message": (
                        f"Dentro do limite legal ({label_150}): {format_br_number(total_150_ppm)} ppm / 150,00 ppm máx."
                    ),
                }
            )

    # 2. Etoxiquim em cães (máx. 100 mg/kg)
    if "Etoxiquim" in ppm_map:
        etox_ppm = ppm_map["Etoxiquim"]
        etox_pct = pct_map["Etoxiquim"]
        max_dose_dogs = 100.0 / (etox_pct * 10.0) if etox_pct > 0 else 0.0
        if etox_ppm > 100.0 + 1e-9:
            alerts.append(
                {
                    "level": "warning",
                    "message": (
                        f"Atenção para CÃES (Etoxiquim): {format_br_number(etox_ppm)} ppm excede o teto de 100,00 ppm "
                        f"para alimentação de cães (máx. para cães: {format_br_number(max_dose_dogs, 3)} kg/ton)."
                    ),
                }
            )

    # 3. Propilgalato (máx. 100 mg/kg na dieta total)
    if "Propilgalato" in ppm_map:
        pg_ppm = ppm_map["Propilgalato"]
        pg_pct = pct_map["Propilgalato"]
        max_dose_pg = 100.0 / (pg_pct * 10.0) if pg_pct > 0 else 0.0
        if pg_pct > 0:
            max_legal_doses.append(max_dose_pg)
        if pg_ppm > 100.0 + 1e-9:
            alerts.append(
                {
                    "level": "error",
                    "message": (
                        f"LIMITE REGULATÓRIO EXCEDIDO (Propilgalato): aporte de "
                        f"{format_br_number(pg_ppm)} ppm ultrapassa o máximo legal de 100,00 ppm na dieta total "
                        f"(dosagem máx. legal: {format_br_number(max_dose_pg, 3)} kg/ton)."
                    ),
                }
            )
        else:
            alerts.append(
                {
                    "level": "success",
                    "message": (
                        f"Dentro do limite legal (Propilgalato): {format_br_number(pg_ppm)} ppm / 100,00 ppm máx."
                    ),
                }
            )

    max_legal_overall = min(max_legal_doses) if max_legal_doses else None
    return alerts, max_legal_overall


# =============================================================================
# BLOCO 5: CAMADA DE APRESENTAÇÃO (UI STREAMLIT)
# =============================================================================

def render_alert_list(alerts: List[Dict[str, str]]) -> None:
    """Renderiza alertas regulatórios com severidade adequada."""
    for al in alerts:
        lvl = al["level"]
        if lvl == "error":
            st.error(al["message"])
        elif lvl == "warning":
            st.warning(al["message"])
        else:
            st.success(al["message"])


def render_product_detail_and_simulator(
    prod_row: pd.Series, df_gar: pd.DataFrame
) -> None:
    """Exibe a ficha técnica limpa (sem Revisão/Data/Aplicação) e o simulador de bancada."""
    sku = prod_row["COD_ITEM"]
    nome = prod_row["PRODUTO_FT"]
    cat = prod_row["CATEGORIA_FT"]
    linha = prod_row["LINHA"]
    estado = prod_row["ESTADO_FISICO"]
    esp = prod_row["CODIGO_ESP"]
    limite = prod_row["LIMITE_REGULATORIO"] or "Conforme legislação local"
    composicao = prod_row["COMPOSICAO_FT"] or "-"

    esp_tag = f" &nbsp;·&nbsp; <span>Ref. ESP: <strong>{html.escape(esp)}</strong></span>" if esp else ""

    st.markdown(
        f"""
        <div class="cfs-card">
            <div style="margin-bottom:8px;">
                <span class="cfs-sku-badge">SKU {html.escape(sku)}</span>
                <span class="cfs-cat-badge">{html.escape(cat)}</span>
                <span class="cfs-state-badge">{html.escape(estado)}</span>
            </div>
            <h3 style="margin:0 0 6px 0; color:{CFS_SLATE};">{html.escape(nome)}</h3>
            <p class="cfs-muted" style="margin:0;">
                Linha: <strong>{html.escape(linha)}</strong>{esp_tag}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_info1, col_info2 = st.columns([1.3, 1])
    with col_info1:
        st.markdown("**Composição (referência descritiva)**")
        st.info(composicao)
    with col_info2:
        st.markdown("**Limite Regulatório**")
        st.warning(limite)

    guarantees = get_product_guarantees(df_gar, sku)
    if guarantees.empty:
        st.warning("Este produto não possui garantias cadastradas na aba Garantias_Ativos.")
        return

    st.markdown("#### Simulador de Dosagem (Bancada)")
    col_d1, col_d2 = st.columns([1, 2])
    with col_d1:
        dose_str = st.text_input(
            "Dosagem na ração / dieta (kg/ton)",
            value="1,00",
            key=f"sim_dose_{sku}",
            help="Digite diretamente no padrão brasileiro (ex.: 0,50 ou 1,00 ou 2,50).",
        )
    dose_val, dose_err = parse_br_float(dose_str)
    if dose_err or dose_val is None:
        st.error(dose_err or "Dosagem inválida.")
        return

    delivery_df = calculate_dosage_delivery(guarantees, dose_val)
    alerts, max_legal = evaluate_regulatory_alerts(delivery_df, limite, sku)

    with col_d2:
        if max_legal is not None:
            st.metric(
                label="Dosagem Máxima Legal Estimada",
                value=f"{format_br_number(max_legal, 3)} kg/ton",
                help="Calculada automaticamente a partir do limite legal mais restritivo entre os ativos do produto.",
            )
        else:
            st.metric(
                label="Dosagem Simulada",
                value=f"{format_br_number(dose_val, 2)} kg/ton",
            )

    display_df = delivery_df[
        ["ativo_padronizado", "garantia_fmt", "aporte_fmt", "tipo_declaracao"]
    ].rename(
        columns={
            "ativo_padronizado": "Princípio Ativo",
            "garantia_fmt": "Nível de Garantia (FT)",
            "aporte_fmt": f"Aporte na Dieta ({format_br_number(dose_val)} kg/ton)",
            "tipo_declaracao": "Classificação",
        }
    )
    st.dataframe(display_df, use_container_width=True, hide_index=True)

    if any(delivery_df["tipo_declaracao"] != "Principal"):
        st.caption(
            "Nota técnica: este produto possui dupla declaração (sal/polímero + ácido/equivalente). "
            "Os valores são exibidos separadamente para evitar dupla contagem de ativos."
        )

    if alerts:
        st.markdown("**Validação Regulatória**")
        render_alert_list(alerts)


def render_comparator_tab(df_prod: pd.DataFrame, df_gar: pd.DataFrame) -> None:
    """Comparador lado a lado de 2 produtos CFS com dosagens independentes."""
    st.markdown("#### Comparador Lado a Lado (2 Produtos CFS)")
    st.caption("Selecione dois produtos por SKU ou nome e simule dosagens independentes em kg/ton.")

    options = [f"{r['COD_ITEM']} — {r['PRODUTO_FT']} ({r['ESTADO_FISICO']})" for _, r in df_prod.iterrows()]
    label_to_sku = {opt: r["COD_ITEM"] for opt, (_, r) in zip(options, df_prod.iterrows())}

    c1, c2 = st.columns(2)
    with c1:
        sel_a = st.selectbox("Produto A", options=options, index=0, key="comp_prod_a")
        dose_a_str = st.text_input("Dosagem Produto A (kg/ton)", value="1,00", key="comp_dose_a")
    with c2:
        default_b = 1 if len(options) > 1 else 0
        sel_b = st.selectbox("Produto B", options=options, index=default_b, key="comp_prod_b")
        dose_b_str = st.text_input("Dosagem Produto B (kg/ton)", value="1,00", key="comp_dose_b")

    dose_a, err_a = parse_br_float(dose_a_str)
    dose_b, err_b = parse_br_float(dose_b_str)
    if err_a or dose_a is None:
        st.error(f"Produto A: {err_a}")
        return
    if err_b or dose_b is None:
        st.error(f"Produto B: {err_b}")
        return

    sku_a, sku_b = label_to_sku[sel_a], label_to_sku[sel_b]
    row_a = df_prod[df_prod["COD_ITEM"] == sku_a].iloc[0]
    row_b = df_prod[df_prod["COD_ITEM"] == sku_b].iloc[0]

    gar_a = get_product_guarantees(df_gar, sku_a)
    gar_b = get_product_guarantees(df_gar, sku_b)
    del_a = calculate_dosage_delivery(gar_a, dose_a)
    del_b = calculate_dosage_delivery(gar_b, dose_b)

    summary_df = pd.DataFrame(
        [
            {"Atributo": "SKU (COD_ITEM)", "Produto A": row_a["COD_ITEM"], "Produto B": row_b["COD_ITEM"]},
            {"Atributo": "Produto", "Produto A": row_a["PRODUTO_FT"], "Produto B": row_b["PRODUTO_FT"]},
            {"Atributo": "Categoria / Linha", "Produto A": f"{row_a['CATEGORIA_FT']} ({row_a['LINHA']})", "Produto B": f"{row_b['CATEGORIA_FT']} ({row_b['LINHA']})"},
            {"Atributo": "Estado Físico", "Produto A": row_a["ESTADO_FISICO"], "Produto B": row_b["ESTADO_FISICO"]},
            {"Atributo": "Dosagem Simulada", "Produto A": f"{format_br_number(dose_a)} kg/ton", "Produto B": f"{format_br_number(dose_b)} kg/ton"},
            {"Atributo": "Limite Regulatório", "Produto A": row_a["LIMITE_REGULATORIO"], "Produto B": row_b["LIMITE_REGULATORIO"]},
            {"Atributo": "Composição (referência)", "Produto A": row_a["COMPOSICAO_FT"], "Produto B": row_b["COMPOSICAO_FT"]},
        ]
    )
    st.dataframe(summary_df, use_container_width=True, hide_index=True)

    all_actives = sorted(
        set(del_a["ativo_padronizado"].tolist() if not del_a.empty else [])
        | set(del_b["ativo_padronizado"].tolist() if not del_b.empty else [])
    )
    map_a = {r["ativo_padronizado"]: r for _, r in del_a.iterrows()} if not del_a.empty else {}
    map_b = {r["ativo_padronizado"]: r for _, r in del_b.iterrows()} if not del_b.empty else {}

    comp_rows = []
    for ativo in all_actives:
        ra = map_a.get(ativo)
        rb = map_b.get(ativo)
        gar_a_txt = ra["garantia_fmt"] if ra is not None else "-"
        gar_b_txt = rb["garantia_fmt"] if rb is not None else "-"
        ap_a_txt = ra["aporte_fmt"] if ra is not None else "-"
        ap_b_txt = rb["aporte_fmt"] if rb is not None else "-"

        diff_txt = "-"
        if ra is not None and rb is not None and ra["unidade_aporte"] == rb["unidade_aporte"]:
            diff_val = float(ra["aporte_num"]) - float(rb["aporte_num"])
            sign = "+" if diff_val > 0 else ""
            diff_txt = f"{sign}{format_br_compact(diff_val)} {ra['unidade_aporte']}"

        comp_rows.append(
            {
                "Princípio Ativo": ativo,
                f"Garantia A ({row_a['COD_ITEM']})": gar_a_txt,
                f"Aporte A ({format_br_number(dose_a)} kg/t)": ap_a_txt,
                f"Garantia B ({row_b['COD_ITEM']})": gar_b_txt,
                f"Aporte B ({format_br_number(dose_b)} kg/t)": ap_b_txt,
                "Diferença (A − B)": diff_txt,
            }
        )

    st.markdown("**Comparativo de Garantias e Aporte na Dieta**")
    st.dataframe(pd.DataFrame(comp_rows), use_container_width=True, hide_index=True)

    alerts_a, _ = evaluate_regulatory_alerts(del_a, row_a["LIMITE_REGULATORIO"], sku_a)
    alerts_b, _ = evaluate_regulatory_alerts(del_b, row_b["LIMITE_REGULATORIO"], sku_b)

    ca_al, cb_al = st.columns(2)
    with ca_al:
        st.markdown(f"**Status Regulatório — {row_a['PRODUTO_FT']}**")
        if alerts_a:
            render_alert_list(alerts_a)
        else:
            st.info("Sem restrição quantitativa específica cadastrada.")
    with cb_al:
        st.markdown(f"**Status Regulatório — {row_b['PRODUTO_FT']}**")
        if alerts_b:
            render_alert_list(alerts_b)
        else:
            st.info("Sem restrição quantitativa específica cadastrada.")


def main() -> None:
    icon = find_logo_path("logo_cfs_icon.jpg") or "🧪"
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon=icon,
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_cfs_css()
    require_authentication()

    configured_sid = get_configured_sheet_id()

    # Barra lateral: logotipo, conexão online Google Sheets, atualização e logout
    with st.sidebar:
        logo = find_logo_path("logo_cfs.jpg")
        if logo:
            st.image(logo, use_container_width=True)

        st.markdown("### Conexão Online (Google Sheets)")
        sidebar_sheet_input = st.text_input(
            "Link ou ID da Planilha Online",
            value=configured_sid,
            placeholder="Cole o link do Google Sheets...",
            help="Configurado automaticamente via st.secrets['SHEET_ID'] no Streamlit Cloud, ou cole aqui para testar.",
        )
        active_sheet_id = extract_sheet_id(sidebar_sheet_input)

        if st.button("🔄 Atualizar Base Online", use_container_width=True):
            load_from_google_sheets.clear()
            st.rerun()

        st.divider()
        if st.button("Sair / Bloquear acesso", use_container_width=True):
            st.session_state["authenticated"] = False
            st.rerun()

    # Carregamento da base: prioridade 100% Google Sheets online; fallback local apenas se sem SHEET_ID
    df_prod = pd.DataFrame()
    df_gar = pd.DataFrame()
    source_label = ""

    if active_sheet_id:
        try:
            df_prod, df_gar, sync_time = load_from_google_sheets(active_sheet_id)
            source_label = f"Google Sheets Online · Sincronizado em {sync_time}"
            with st.sidebar:
                st.success(f"Conectado: {len(df_prod)} produtos | {len(df_gar)} garantias")
                st.caption(f"Última sync: {sync_time}")
        except Exception as exc:
            st.error(
                f"Não foi possível ler a planilha online (ID: `{active_sheet_id}`).\n\n"
                f"**Detalhe:** {exc}\n\n"
                "Verifique se a planilha está compartilhada como **Qualquer pessoa com o link (Leitor)** "
                f"e se possui as abas **`{ABA_PRODUTOS}`** e **`{ABA_GARANTIAS}`**."
            )
            st.stop()
    elif Path(DEFAULT_EXCEL_PATH).is_file():
        try:
            df_prod, df_gar = load_excel_from_path(DEFAULT_EXCEL_PATH)
            source_label = f"Fallback local ({DEFAULT_EXCEL_PATH}) — configure SHEET_ID para modo online"
            with st.sidebar:
                st.warning("Modo fallback local ativo. Configure SHEET_ID em Secrets para ler online.")
        except Exception as exc:
            st.error(f"Erro ao carregar fallback local: {exc}")
            st.stop()
    else:
        st.warning(
            "Nenhuma planilha online configurada ainda. Cole o link do Google Sheets na barra lateral "
            "ou configure `SHEET_ID` em **Settings → Secrets** no Streamlit Cloud."
        )
        st.stop()

    # Cabeçalho principal
    st.markdown(
        f"""
        <div class="cfs-header">
            <h1>Consulta de Fichas Técnicas & Simulador — CFS Feed</h1>
            <p>{len(df_prod)} produtos vigentes · {len(df_gar)} níveis de garantia normalizados · {html.escape(source_label)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_consulta, tab_comparador = st.tabs(
        ["🔍 Consulta de FT & Simulador", "⚖️ Comparador (2 Produtos)"]
    )

    # -------------------------------------------------------------------------
    # ABA 1: CONSULTA DE FT & SIMULADOR
    # -------------------------------------------------------------------------
    with tab_consulta:
        st.markdown("#### Filtros de Busca")
        c_search, c_cat = st.columns([1.2, 1.8])
        with c_search:
            search_query = st.text_input(
                "Busca rápida (Nome, SKU X.XX.XXX ou Código ESP)",
                value="",
                placeholder="Ex.: 1.01.037, Xtendra 518 ou ESPXT 091",
            )
        with c_cat:
            available_cats = [c for c in CATEGORY_ORDER if c in set(df_prod["CATEGORIA_FT"])]
            extra_cats = sorted(set(df_prod["CATEGORIA_FT"]) - set(available_cats))
            selected_categories = st.multiselect(
                "Categoria",
                options=available_cats + extra_cats,
                default=[],
                placeholder="Selecione uma ou mais categorias...",
            )

        c_state, c_act, c_mode = st.columns([1, 1.7, 0.9])
        with c_state:
            all_states = sorted([s for s in df_prod["ESTADO_FISICO"].unique() if s])
            selected_states = st.multiselect(
                "Estado Físico",
                options=all_states,
                default=[],
                placeholder="Todos os estados",
            )
        with c_act:
            all_actives = sorted(df_gar["ativo_padronizado"].unique().tolist())
            selected_actives = st.multiselect(
                "Princípios Ativos",
                options=all_actives,
                default=[],
                placeholder="Filtrar por molécula(s)...",
            )
        with c_mode:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            exact_match = st.checkbox(
                "Match exato de ativos",
                value=True,
                help="Quando marcado, retorna apenas produtos que contenham exatamente os ativos selecionados.",
            )

        has_any_filter = bool(
            search_query.strip() or selected_categories or selected_states or selected_actives
        )

        if not has_any_filter:
            st.info(
                "Selecione uma **Categoria**, um **Princípio Ativo** ou digite um **Nome / SKU (X.XX.XXX)** acima para iniciar a consulta."
            )
        else:
            filtered = filter_products(
                df_prod=df_prod,
                df_gar=df_gar,
                search_query=search_query,
                selected_categories=selected_categories,
                selected_states=selected_states,
                selected_actives=selected_actives,
                exact_active_match=exact_match,
            )

            if filtered.empty:
                st.warning(
                    "Nenhum produto encontrado com os filtros informados. "
                    "Dica: se selecionou múltiplos ativos, tente desmarcar 'Match exato de ativos' ou limpar a busca."
                )
            else:
                st.markdown(f"**{len(filtered)} produto(s) encontrado(s)**")
                summary_cols = filtered[
                    ["COD_ITEM", "CATEGORIA_FT", "LINHA", "PRODUTO_FT", "ESTADO_FISICO", "GARANTIAS_ATIVOS"]
                ].rename(
                    columns={
                        "COD_ITEM": "SKU (COD_ITEM)",
                        "CATEGORIA_FT": "Categoria",
                        "LINHA": "Linha",
                        "PRODUTO_FT": "Produto",
                        "ESTADO_FISICO": "Estado Físico",
                        "GARANTIAS_ATIVOS": "Níveis de Garantia",
                    }
                )
                st.dataframe(summary_cols, use_container_width=True, hide_index=True)

                st.divider()
                prod_labels = [
                    f"{r['COD_ITEM']} — {r['PRODUTO_FT']} ({r['ESTADO_FISICO']})"
                    for _, r in filtered.iterrows()
                ]
                selected_label = st.selectbox(
                    "Selecione o produto para abrir a Ficha Técnica e simular dosagem:",
                    options=prod_labels,
                    index=0,
                )
                selected_sku = selected_label.split(" — ", 1)[0].strip()
                selected_row = filtered[filtered["COD_ITEM"] == selected_sku].iloc[0]
                render_product_detail_and_simulator(selected_row, df_gar)

    # -------------------------------------------------------------------------
    # ABA 2: COMPARADOR LADO A LADO (2 PRODUTOS)
    # -------------------------------------------------------------------------
    with tab_comparador:
        render_comparator_tab(df_prod, df_gar)


if __name__ == "__main__":
    main()