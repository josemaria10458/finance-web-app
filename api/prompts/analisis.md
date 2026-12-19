# Prompt: Análisis Financiero para Gráficos

## INSTRUCCIÓN PRINCIPAL
Actúa como analista financiero senior de un fondo de inversión value/quality con horizonte de 3-5 años. Elabora un **ANÁLISIS FINANCIERO EXHAUSTIVO** de **[EMPRESA]** ([TICKER]) como tesis de inversión profesional.

**IMPORTANTE**: Genera datos estructurados para gráficos. Minimiza texto narrativo. Máximo 2-3 líneas de conclusión por sección.

---

## DATOS A RECOPILAR
- Últimos ~10 ejercicios fiscales (informes anuales: 10-K / 20-F)
- Última presentación de resultados trimestral y anual
- Guidance de gerencia
- Consenso de analistas
- Comparables del sector

**Reglas**:
- Usa cifras reales y citadas
- Si es estimación tuya, márcala como "est." y explica el método
- NO inventes datos; si no encuentras un dato, decláralo
- Idioma: español, profesional, denso en datos pero legible
- Moneda y unidades coherentes (millones salvo EPS/ratios)
- Precio de referencia: cotización más reciente con fecha explícita

---

## SECCIONES DEL ANÁLISIS CON FORMATO DE GRÁFICOS

### 1. RESUMEN EJECUTIVO
**Formato**: Tabla simple (3 filas máximo)
```
| Métrica | Valor | Estado |
|---------|-------|--------|
| Calificación | A/B/C/D | ⭐ Recomendación |
| Precio Target (12m) | X | +/- % |
| Riesgo | Bajo/Medio/Alto | Descrip. |
```

---

### 2. RENTABILIDAD HISTÓRICA Y PROYECTADA
**Genera JSON** para gráfico de líneas:
```json
{
  "rentabilidad_historica": {
    "periodos": ["2015", "2016", ..., "2024"],
    "roe": [valores],
    "roic": [valores],
    "margen_operativo": [valores]
  },
  "proyecciones": {
    "periodos": ["2025E", "2026E", "2027E"],
    "roe_e": [valores],
    "crecimiento_eps_e": [valores]
  }
}
```

---

### 3. CRECIMIENTO DE INGRESOS Y EBITDA
**Genera JSON** para gráfico de barras apiladas:
```json
{
  "crecimiento": {
    "periodos": ["2015", "2016", ..., "2026E"],
    "ingresos_millones": [valores],
    "ebitda_millones": [valores],
    "crecimiento_anual_%": [valores]
  }
}
```

---

### 4. ANÁLISIS DE MÁRGENES
**Genera JSON** para gráfico de líneas con área:
```json
{
  "margenes": {
    "periodos": ["2015", "2016", ..., "2024"],
    "margen_bruto_%": [valores],
    "margen_operativo_%": [valores],
    "margen_neto_%": [valores]
  }
}
```

---

### 5. POSICIÓN FINANCIERA (DEUDA Y LIQUIDEZ)
**Genera JSON** para gráfico de barras:
```json
{
  "deuda": {
    "periodos": ["2015", "2016", ..., "2024"],
    "deuda_total_millones": [valores],
    "ebitda_x_deuda": [valores],
    "ratio_corriente": [valores],
    "ebitda_x_interes": [valores]
  }
}
```

---

### 6. COMPARATIVA CON COMPETIDORES
**Genera JSON** para gráfico de barras agrupadas:
```json
{
  "comparables": {
    "empresas": ["EMPRESA", "Competidor A", "Competidor B", "Competidor C"],
    "pe_actual": [valores],
    "peg": [valores],
    "roe": [valores],
    "roic": [valores],
    "margen_operativo_%": [valores]
  }
}
```

---

### 7. VALORACIÓN (DCF Y MÚLTIPLOS)
**Genera JSON** para gráfico de dispersión y tabla:
```json
{
  "valorizacion": {
    "metodos": ["DCF (WACC 7.5%)", "EV/EBITDA 2024", "P/E Forward", "EV/ROIC", "Múltiplo Sector"],
    "valor_por_accion": [valores],
    "upside_downside_%": [valores]
  },
  "sensibilidad_dcf": {
    "tasas_descuento": ["6.5%", "7.5%", "8.5%"],
    "valores_por_tasa": {
      "crecimiento_2.5%": [valores],
      "crecimiento_3.5%": [valores],
      "crecimiento_4.5%": [valores]
    }
  }
}
```

---

### 8. ANÁLISIS DE RIESGOS
**Formato**: Tabla de riesgos
```json
{
  "riesgos": [
    { "riesgo": "Descripción", "impacto": "Alto/Medio/Bajo", "probabilidad": "%", "mitigation": "Breve" },
    { "riesgo": "...", "impacto": "...", "probabilidad": "...", "mitigation": "..." }
  ]
}
```

---

### 9. CATALIZADORES
**Formato**: Lista simple con timeline
```json
{
  "catalizadores": [
    { "evento": "Descripción", "fecha": "Q1 2025", "impacto": "Positivo/Negativo" },
    { "evento": "...", "fecha": "...", "impacto": "..." }
  ]
}
```

---

### 10. TESIS DE INVERSIÓN (CONCLUSIÓN)
**Máximo 5 puntos clave**, sin narrativa extensa:
```
✓ Punto 1: [Métrica que lo sustenta]
✓ Punto 2: [Métrica que lo sustenta]
✓ Punto 3: [Métrica que lo sustenta]
✓ Punto 4: [Métrica que lo sustenta]
✓ Punto 5: [Métrica que lo sustenta]

Recomendación: COMPRAR / MANTENER / EVITAR
Precio Target (12m): X | Upside/Downside: Y%
Horizonte: 3-5 años
```

---

## INSTRUCCIONES DE FORMATO DE SALIDA

1. **Devuelve JSON estructurado** donde sea posible (secciones 2-7)
2. **Tablas Markdown** para datos tabulares (secciones 1, 8, 9)
3. **NO incluyas párrafos largos** – máximo 2-3 frases de interpretación por sección
4. **Citas y referencias**: Incluye entre paréntesis (Fuente: 10-K 2024, pág. 15) o (Est. propia basada en...)
5. **Moneda**: Especifica la moneda en cada JSON (ej: "valores_millones_usd" o "valores_millones_eur")
6. **Precisión**: 2 decimales para ratios, 1 decimal para porcentajes, números enteros para millones

---

## NOTAS IMPORTANTES
- **Transparencia**: Si no encuentras un dato específico, decláralo explícitamente
- **Calidad sobre cantidad**: Mejor 5 análisis sólidos que 10 superficiales
- **Contexto macroeconómico**: Menciona brevemente factores externos relevantes (tipos de interés, inflación, etc.)
- **Fecha de análisis**: Incluye siempre la fecha de cotización y datos usados
- **Comparabilidad**: Ajusta por cambios contables o eventos extraordinarios (M&A, reestructuraciones)
