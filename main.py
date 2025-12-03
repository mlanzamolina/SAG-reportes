import os
import sys
import math
import base64
import requests
import tkinter as tk
from tkinter import messagebox
from tkcalendar import DateEntry
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from PIL import Image

# reportlab
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle
from reportlab.lib.pagesizes import landscape, LEGAL
from reportlab.lib import colors
from reportlab.lib.units import mm
from multiprocessing import cpu_count
# --------------------------------------------------------------------
# CONFIGURACIONES GENERALES
# --------------------------------------------------------------------
baseUrl= "https://dcc8-190-5-121-74.ngrok-free.app/"
API_URL = f"{baseUrl}api/reportes/display-nuevo-reporte-tec"
QR_GENERATOR_URL = f"{baseUrl}api/generate-qr-file-base64"
BACKGROUND_IMAGE_PATH = "OFICIAL  ACTA DE LIQUIDACION VIRTUAL PDF2.png"

# Ajusta si lo deseas
ITEMS_PER_PAGE = 5
BATCH_SIZE = 50
MAX_CONCURRENT_QR = 5
OUTPUT_FILE_PREFIX = "reporte/"

# Diccionario “global” para almacenar datos de coordinadores, etc.
# Se puede actualizar tras leer la GUI
REPORT_DETAILS = {
    "entrega": "normal",
    "reportName": "",
    "startDate": "",
    "endDate": "",
    "jefeDepartamental": "",
    "dniCoordinadorDepartamental": "",
    "phoneCoordinadorDepartamental": "",
    "jefeRegional": "",
    "dniCoordinadorRegional": "",
    "phoneCoordinadorRegional": ""
}

# --------------------------------------------------------------------
# FUNCIONES DE LÓGICA
# --------------------------------------------------------------------


def format_phone_number(telefono: str) -> str:
    """ Formatea teléfono al estilo JavaScript del ejemplo """
    if not telefono:
        return "sin teléfono"
    telefono = telefono.strip()
    if all(ch == '0' for ch in telefono):
        return "sin teléfono"
    if len(telefono) == 8 and telefono.isdigit():
        return telefono[:4] + "-" + telefono[4:]
    if len(telefono) == 9 and telefono[4] == '-':
        return telefono
    return "sin teléfono"


def load_report_data(params: dict = None):
    """
    Llama a la API con los parámetros dados,
    asumiendo que retorna un JSON con {"data": [...]}.
    """
    try:
        resp = requests.get(API_URL, params=params)
        resp.raise_for_status()
        json_data = resp.json()
        return json_data["data"]
    except Exception as e:
        messagebox.showerror(
            "Error", f"Error al obtener datos del reporte: {e}")
        return []


def to_base64_url(string: str) -> str:
    """Convierte a base64 'URL-safe' (sin +, /, =)."""
    b64 = base64.b64encode(string.encode("utf-8")).decode("utf-8")
    return b64.replace('+', '-').replace('/', '_').replace('=', '')


def construct_full_url(item: dict) -> str:
    """
    Construye la URL final con datos de REPORT_DETAILS.
    """
    base_url = "https://sag.rnp.hn"
    extra_params = {
        "BeneficiarioId": item.get("beneficiarioId", "sinId"),
        "BeneficioConcretoId": item.get("beneficioConcretoId", "sinBen"),
        "jefeDepartamental": REPORT_DETAILS["jefeDepartamental"],
        "jefeRegional": REPORT_DETAILS["jefeRegional"],
        "dniCoordinadorDepartamental": REPORT_DETAILS["dniCoordinadorDepartamental"],
        "dniCoordinadorRegional": REPORT_DETAILS["dniCoordinadorRegional"],
        "phoneCoordinadorDepartamental": REPORT_DETAILS["phoneCoordinadorDepartamental"],
        "phoneCoordinadorRegional": REPORT_DETAILS["phoneCoordinadorRegional"]
    }
    query_string = "&".join(f"{k}={v}" for k, v in extra_params.items())
    return f"{base_url}/api/download-pdf?{query_string}"


def fetch_single_qr_code(item: dict):
    """
    Llama a /api/generate-qr-file-base64?data=<...> y
    guarda el resultado en item["base64QRCode"].
    """
    try:
        full_url = construct_full_url(item)
        encrypted = to_base64_url(full_url)
        resp = requests.get(QR_GENERATOR_URL, params={
                            "data": encrypted}, timeout=15)
        resp.raise_for_status()
        raw_b64 = resp.text.strip()
        item["base64QRCode"] = raw_b64
    except Exception as ex:
        print(
            f"Error generando QR para item con ID {item.get('beneficiarioId')}: {ex}")
        item["base64QRCode"] = None


def fetch_qr_codes_concurrently(data: list, max_concurrent=5):
    """Genera los QRs en paralelo utilizando todos los núcleos disponibles."""
    max_concurrent = cpu_count()
    with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
            executor.map(fetch_single_qr_code, data)


def generate_pdfs(report_data: list, items_per_page: int, report_name: str):
    """
    Crea un único PDF con múltiples páginas, 
    cada página con 'items_per_page' registros (agrupados por 'municipio').
    """

    # Cargar imagen de fondo (si existe)
    try:
        bg_image = Image.open(BACKGROUND_IMAGE_PATH)
    except:
        bg_image = None

    current_item_idx = 0
    n = len(report_data)
    page_number = 1
    index_counter = 1

    # Crear el único PDF
    if not os.path.exists(OUTPUT_FILE_PREFIX):
        os.makedirs(OUTPUT_FILE_PREFIX)
        
    filename = f"{OUTPUT_FILE_PREFIX+report_name}.pdf"
    print(f"Creando archivo PDF: {filename}")
    c = canvas.Canvas(filename, pagesize=landscape(LEGAL))

    while current_item_idx < n:
        if page_number > 1:
            c.showPage()

        # Imagen de fondo
        if bg_image:
            page_width, page_height = landscape(LEGAL)
            c.drawImage(
                BACKGROUND_IMAGE_PATH,
                0,
                0,
                width=page_width,
                height=page_height
            )

        # Recolectar items para la página (mismo municipio, hasta items_per_page)
        page_items = []
        current_municipio = report_data[current_item_idx].get("municipio", "SinMunicipio")
        count = 0
        while (
            current_item_idx < n 
            and report_data[current_item_idx].get("municipio") == current_municipio
            and count < items_per_page
        ):
            page_items.append(report_data[current_item_idx])
            current_item_idx += 1
            count += 1

        # Correlativo Municipal
        actual_municipio_correlativo = page_items[0].get("municipioCorrelativo", "NA")

        # Texto superior
        c.setFont("Helvetica-Bold", 8)
        c.drawString(10*mm, 200*mm, "Tipo de Acta: Acta de Entrega a Beneficiario Propietario")
        c.drawString(10*mm, 195*mm, f"Correlativo Municipal: AEBP-F-{actual_municipio_correlativo}-{page_number}")
        c.drawString(10*mm, 190*mm, "Tipo de Insumo: Fertilizante")
        c.drawString(10*mm, 185*mm, f"Municipio: {current_municipio}")

        # Construir tabla
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import Paragraph
        from reportlab.lib.enums import TA_CENTER
        
        # Define paragraph style for headers and cells
        header_style = ParagraphStyle(
            "Header",
            fontName="Helvetica-Bold",
            fontSize=6,
            leading=8,  # Line height for multiple lines
            alignment=TA_CENTER
)

        # Define paragraph style for wrapping
        paragraph_style = ParagraphStyle(
            "Normal",
            fontName="Helvetica",
            fontSize=6,
            leading=8,  # Adjusted for better line spacing
            alignment=TA_CENTER
        )

        def create_wrapped_text(text):
            """Wraps text inside a Paragraph to allow line breaks in table cells"""
            if not text:
                return Paragraph("-", paragraph_style)  # Placeholder for empty cells
            return Paragraph(text.replace("\n", "<br />"), paragraph_style)
        table_data = []
# Wrap headers
        headers = [
            "Correlativo", "Fecha Entrega", "Nombre Completo", "Identidad",
            "Sexo", "Teléfono", "Etnia", "Fecha Nac.", "Dirección",
            "Integrantes", "Área Cultivada", "Cantidad", "Unidad",
            "Tipo Beneficio", "QR", "Técnico", "DNI Téc.", "Tel. Téc.",
            "Departamento", "Municipio", "Bodega"
        ]
        wrapped_headers = [create_wrapped_text(h) for h in headers]

        table_data = [wrapped_headers]  # Add wrapped headers to the table
        areaCultivadaPorPaginaCounter = 0

        for item in page_items:
            derecho_value = item.get("derecho", 0)
            areaCultivadaPorPaginaCounter += derecho_value

            row = [
                create_wrapped_text(str(index_counter)),
                create_wrapped_text(str(item.get("fechaEntrega", ""))),
                create_wrapped_text(item.get("nombreCompleto", "")),
                create_wrapped_text(item.get("identidad", "")),
                create_wrapped_text(item.get("sexo", "")),
                create_wrapped_text(item.get("telefono", "")),
                create_wrapped_text(item.get("etnia", "")),
                create_wrapped_text(str(item.get("fechaNacimiento", ""))),
                create_wrapped_text(item.get("direccion", "")),
                create_wrapped_text(str(item.get("numeroIntegrantes", ""))),
                create_wrapped_text(str(item.get("areaCultivada", ""))),
                create_wrapped_text(str(derecho_value)),
                create_wrapped_text(str(item.get("prefiCorrelativo", ""))),
                create_wrapped_text(item.get("beneficio", "")),
                create_wrapped_text("QR_HERE"),  # Placeholder for QR code
                create_wrapped_text(item.get("usuarioEntrega", "")),
                create_wrapped_text(item.get("dni", "")),
                create_wrapped_text(item.get("phoneNumber", "")),
                create_wrapped_text(item.get("departamento", "")),
                create_wrapped_text(item.get("municipio", "")),
                create_wrapped_text(item.get("bodega", ""))
            ]
            table_data.append(row)
            index_counter += 1

        # **Updated Table Column Widths (+5 mm for non-single char columns)**
        TABLE_COLUMN_WIDTHS = [
            5*mm,  # Correlativo (Single char, unchanged)
            17.5*mm,  # Fecha Entrega (+5 mm)
            25*mm,  # Nombre Completo (+5 mm)
            20*mm,  # Identidad (+5 mm)
            15*mm,  # Sexo (Single char, unchanged)
            17.5*mm,  # Teléfono (+5 mm)
            15*mm,  # Etnia (+5 mm)
            17.5*mm,  # Fecha Nac. (+5 mm)
            22.5*mm,  # Dirección (+5 mm)
            5*mm,  # Integrantes (Single char, unchanged)
            5*mm,  # Área Cultivada (+5 mm)
            5*mm,  # Cantidad (+5 mm)
            5*mm,  # Unidad (Single char, unchanged)
            15*mm,  # Tipo Beneficio (+5 mm)
            20*mm,  # QR (+5 mm)
            20*mm,  # Técnico (+5 mm)
            17.5*mm,  # DNI Técnico (+5 mm)
            17.5*mm,  # Tel. Técnico (+5 mm)
            17.5*mm,  # Departamento (+5 mm)
            17.5*mm,  # Municipio (+5 mm)
            22.5*mm   # Bodega (+5 mm)
        ]



        # Create Table with New Column Widths
        table = Table(table_data, repeatRows=1, colWidths=TABLE_COLUMN_WIDTHS)

        # Apply Styling
        style = TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#5EC2DA')),  # Header background
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),  # Header text color
            ('FONTSIZE', (0, 0), (-1, 0), 6),  # Header font size
            ('FONTSIZE', (0, 1), (-1, -1), 5),  # Data font size
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),  # Align text to the top
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),  # Center-align text
            ('WORDWRAP', (0, 0), (-1, -1), 'CJK'),  # Ensure word wrapping
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ])

        table.setStyle(style)
        table.wrapOn(c, 320*mm, 100*mm)
        table.drawOn(c, 10*mm, 75*mm)

        # Datos de coordinadores y total
        c.setFont("Helvetica", 7)
        c.drawString(10*mm, 70*mm, f"Coordinador Departamental: {REPORT_DETAILS['jefeDepartamental']}")
        c.drawString(10*mm, 65*mm, f"DNI: {REPORT_DETAILS['dniCoordinadorDepartamental']}")
        c.drawString(10*mm, 60*mm, f"Teléfono: {REPORT_DETAILS['phoneCoordinadorDepartamental']}")

        c.drawString(70*mm, 70*mm, f"Coordinador Regional: {REPORT_DETAILS['jefeRegional']}")
        c.drawString(70*mm, 65*mm, f"DNI: {REPORT_DETAILS['dniCoordinadorRegional']}")
        c.drawString(70*mm, 60*mm, f"Teléfono: {REPORT_DETAILS['phoneCoordinadorRegional']}")

        c.setFont("Helvetica-Bold", 8)
        c.drawString(180*mm, 65*mm, f"Total Entregado: {areaCultivadaPorPaginaCounter}qq")

        page_number += 1

    # Guardar el PDF único
    c.save()
    messagebox.showinfo("Listo", "El reporte PDF se ha generado correctamente.")

# --------------------------------------------------------------------
# FUNCIÓN PRINCIPAL QUE USA LA GUI
# --------------------------------------------------------------------
def generate_report():
    """
    Se llama al hacer clic en "Generate Report". 
    Toma los datos de la GUI, construye params, 
    llama a la API, genera QRs y PDFs.
    """
    
    if not report_name_var.get().strip():
        # add a message box if he wants to continue with name or names of departments and the dates
        messagebox.showwarning("Falta Nombre", "Por favor ingrese un nombre para el reporte.")
        return
    # 1. Llenar REPORT_DETAILS con los valores de la GUI
    REPORT_DETAILS["entrega"] = entrega_var.get()
    REPORT_DETAILS["reportName"] = report_name_var.get().strip()
    REPORT_DETAILS["startDate"] = start_date_var.get().strip()
    REPORT_DETAILS["endDate"] = end_date_var.get().strip()
    REPORT_DETAILS["jefeDepartamental"] = jefe_departamental_var.get().strip()
    REPORT_DETAILS["dniCoordinadorDepartamental"] = dni_departamental_var.get().strip()
    REPORT_DETAILS["phoneCoordinadorDepartamental"] = phone_departamental_var.get().strip()
    REPORT_DETAILS["jefeRegional"] = jefe_regional_var.get().strip()
    REPORT_DETAILS["dniCoordinadorRegional"] = dni_regional_var.get().strip()
    REPORT_DETAILS["phoneCoordinadorRegional"] = phone_regional_var.get().strip()

    # 2. Construir params para la API
    #    Usamos la misma convención que tu ejemplo "?entrega=...&reportName=...&departments=..."
    params = {
        "entrega": REPORT_DETAILS["entrega"],
        "reportName": REPORT_DETAILS["reportName"],
        "startDate": REPORT_DETAILS["startDate"],
        "endDate": REPORT_DETAILS["endDate"],
        "jefeDepartamental": REPORT_DETAILS["jefeDepartamental"],
        "dniCoordinadorDepartamental": REPORT_DETAILS["dniCoordinadorDepartamental"],
        "phoneCoordinadorRegional": REPORT_DETAILS["phoneCoordinadorRegional"],
        "jefeRegional": REPORT_DETAILS["jefeRegional"],
        "dniCoordinadorRegional": REPORT_DETAILS["dniCoordinadorRegional"],
        "phoneCoordinadorDepartamental": REPORT_DETAILS["phoneCoordinadorDepartamental"]
    }

    # 3. Añadir los departamentos seleccionados
    #    - Vamos a enviar 'departments' repetido, y uno para 'departmentNames' con valores concatenados
    selected_guids = []
    selected_names = []
    for dep_name, guid in departments.items():
        if departments_vars[dep_name].get():
            selected_guids.append(guid)
            selected_names.append(dep_name)

    # Si el usuario seleccionó 1+ departamentos
    if selected_guids:
        # requests permite listas => departments=guid1&departments=guid2...
        params["departments"] = selected_guids
        # departmentNames => "Cortés,Atlántida,Comayagua"
        params["departmentNames"] = ",".join(selected_names)

    # 4. Llamar a la API
    data = load_report_data(params)
    if not data:
        messagebox.showwarning("Sin datos", "No se obtuvieron datos para generar el reporte.")
        return

    # 5. Generar QRs en paralelo
    fetch_qr_codes_concurrently(data, max_concurrent=MAX_CONCURRENT_QR)

    # 6. Crear los PDFs
    generate_pdfs(data, ITEMS_PER_PAGE, report_name_var.get().strip())

# --------------------------------------------------------------------
# INTERFAZ GRÁFICA
# --------------------------------------------------------------------
root = tk.Tk()
root.title("Nuevo Reporte")

# Variables de la GUI
entrega_var = tk.StringVar(value="normal")
report_name_var = tk.StringVar()
start_date_var = tk.StringVar()
end_date_var = tk.StringVar()
jefe_departamental_var = tk.StringVar()
dni_departamental_var = tk.StringVar()
phone_regional_var = tk.StringVar()
jefe_regional_var = tk.StringVar()
dni_regional_var = tk.StringVar()
phone_departamental_var = tk.StringVar()

# Frame principal
top_frame = tk.Frame(root)
top_frame.pack(pady=5)

tk.Label(top_frame, text="Report Name").grid(row=0, column=0, sticky="e")
tk.Entry(top_frame, textvariable=report_name_var, width=30).grid(row=0, column=1, pady=2)

tk.Label(top_frame, text="Fecha de inicio").grid(row=1, column=0, sticky="e")
from tkcalendar import DateEntry
DateEntry(top_frame, textvariable=start_date_var, date_pattern='dd/MM/yyyy', width=28).grid(row=1, column=1, pady=2)
#set startdate
start_date_var.set("01/06/2024")

tk.Label(top_frame, text="Fecha de cierre").grid(row=2, column=0, sticky="e")
DateEntry(top_frame, textvariable=end_date_var, date_pattern='dd/MM/yyyy', width=28).grid(row=2, column=1, pady=2)
#set enddate
end_date_var.set("01/10/2024")

tk.Label(top_frame, text="Tipo entrega").grid(row=3, column=0, sticky="e")
radio_frame = tk.Frame(top_frame)
radio_frame.grid(row=3, column=1, sticky="w")
tk.Radiobutton(radio_frame, text="Entrega Normal", variable=entrega_var, value="normal").pack(side=tk.LEFT)
tk.Radiobutton(radio_frame, text="Entrega a Terceros", variable=entrega_var, value="terceros").pack(side=tk.LEFT)

# Columnas para Jefe Regional y Departamental
left_frame = tk.Frame(root, bd=2, relief=tk.GROOVE, padx=5, pady=5)
left_frame.pack(side=tk.LEFT, padx=5, pady=5)

tk.Label(left_frame, text="Jefe Regional").pack()
tk.Entry(left_frame, textvariable=jefe_regional_var, width=40).pack()

tk.Label(left_frame, text="DNI Coordinador Regional").pack()
tk.Entry(left_frame, textvariable=dni_regional_var, width=40).pack()

tk.Label(left_frame, text="Phone Coordinador Regional").pack()
tk.Entry(left_frame, textvariable=phone_regional_var, width=40).pack()

right_frame = tk.Frame(root, bd=2, relief=tk.GROOVE, padx=5, pady=5)
right_frame.pack(side=tk.LEFT, padx=5, pady=5)

tk.Label(right_frame, text="Jefe Departamental").pack()
tk.Entry(right_frame, textvariable=jefe_departamental_var, width=40).pack()

tk.Label(right_frame, text="DNI Coordinador Departamental").pack()
tk.Entry(right_frame, textvariable=dni_departamental_var, width=40).pack()

tk.Label(right_frame, text="Phone Coordinador Departamental").pack()
tk.Entry(right_frame, textvariable=phone_departamental_var, width=40).pack()

# Departamentos
departments = {
    "Cortés": "9BF41F3C-1DBF-4D9F-B484-1D49252CDCEB",
    "Atlántida": "CFEEE650-1A21-7822-00E1-3A0B9EEE9E30",
    "Comayagua": "47D648FE-89C3-4965-A0EF-3A0B9EEEBC8C",
    "Gracias a Dios": "616F39B8-3572-F23F-F18C-3A0D31E28EDB",
    "Islas de la Bahía": "0B2E5AA0-26FB-FE06-A525-3A0D74D4F2C7",
    "Ocotepeque": "F7853571-C674-4CDC-A756-55CA30A48C50",
    "Copán": "EF72DAD7-5661-4459-B0D8-60B050E73405",
    "Valle": "EA63DBD2-DA97-499C-8740-6B94943F53EC",
    "Francisco Morazán": "D31B5978-CF5E-4FC0-835E-7F7C7EAA5EA1",
    "Santa Bárbara": "C89BF106-040F-4962-959D-8A6EEC805A47",
    "Yoro": "A0344681-F9AF-4E2F-A9DA-BD12268BE881",
    "La Paz": "20CE08F9-0F7E-4A70-AFDC-C04B7B616FD2",
    "Colón": "F7285443-3FBC-4EAD-A0B5-C6605B446309",
    "Olancho": "7815787C-F895-495F-B970-C757132AFE86",
    "Choluteca": "4E4C4C8F-8DFC-4172-84BB-D39A9FEDB9E4",
    "Lempira": "B23FE65C-9EE2-478A-92CA-D3CB887FF429",
    "Intibucá": "BE9D9042-D5CD-4600-A0E5-D8D6B4B88518",
    "El Paraíso": "8463A9CF-ABD5-4800-B604-EBCB8AC50152"
}

departments_vars = {dep: tk.BooleanVar() for dep in departments}

dep_frame = tk.Frame(root, bd=2, relief=tk.GROOVE, padx=5, pady=5)
dep_frame.pack(side=tk.LEFT, padx=5, pady=5)

tk.Label(dep_frame, text="Select Departments").pack()
for dep_name in departments.keys():
    tk.Checkbutton(dep_frame, text=dep_name, variable=departments_vars[dep_name]).pack(anchor='w')

# Botones "Select All" / "Deselect All"
def select_all():
    for var in departments_vars.values():
        var.set(True)

def deselect_all():
    for var in departments_vars.values():
        var.set(False)

tk.Button(dep_frame, text="Select All", command=select_all).pack()
tk.Button(dep_frame, text="Deselect All", command=deselect_all).pack()

# Botón final para generar reporte
tk.Button(root, text="Generate Report", command=generate_report, bg="lightblue").pack(pady=10)

root.mainloop()
