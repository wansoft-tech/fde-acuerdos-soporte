"""Contrato de datos del motor: qué entra, qué sale y qué devuelve cuando falla."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

# Por debajo de este valor el modelo no puede afirmar retrabajo ni cambio de alcance.
UMBRAL_CONFIANZA = 0.6


class Rol(str, Enum):
    consultor = "consultor"
    cliente = "cliente"


class Canal(str, Enum):
    mail = "mail"
    whatsapp = "whatsapp"
    ticket = "ticket"


class TipoConsulta(str, Enum):
    pregunta_acuerdo = "pregunta_acuerdo"
    reclamo_funcionamiento = "reclamo_funcionamiento"
    pedido_nuevo = "pedido_nuevo"
    fuera_de_tema = "fuera_de_tema"


class Clasificacion(str, Enum):
    retrabajo = "retrabajo"
    cambio_alcance = "cambio_alcance"
    indeterminada = "indeterminada"
    no_aplica = "no_aplica"


class Entrada(BaseModel):
    """Una consulta tal como llega a soporte."""

    model_config = ConfigDict(str_strip_whitespace=True)

    consulta: str = Field(min_length=10, max_length=2000)
    cliente: str = Field(pattern=r"^[A-Z0-9]{3}$", description="Código del cliente, p. ej. LAQ")
    rol: Rol
    canal: Canal
    notas_internas: Optional[str] = Field(
        default=None,
        max_length=1000,
        description="Notas del ticket que solo ve el consultor (horas, margen, criterio interno).",
    )


class Salida(BaseModel):
    """Lo que el modelo tiene que devolver. Las reglas cruzadas indican el campo que falla."""

    tipo_consulta: TipoConsulta
    clasificacion_preliminar: Clasificacion
    tema: str = Field(min_length=3, max_length=80)
    terminos_busqueda: list[str] = Field(min_length=1, max_length=5)
    respuesta_sugerida: str = Field(min_length=20, max_length=800)
    requiere_repreguntar: bool
    pregunta_al_cliente: Optional[str] = Field(default=None, max_length=300, validate_default=True)
    confianza: float = Field(ge=0.0, le=1.0)

    @field_validator("terminos_busqueda")
    @classmethod
    def terminos_cortos(cls, terminos: list[str]) -> list[str]:
        limpios = [t.strip() for t in terminos]
        if any(not (2 <= len(t) <= 40) for t in limpios):
            raise ValueError("cada término debe tener entre 2 y 40 caracteres")
        return limpios

    @field_validator("clasificacion_preliminar")
    @classmethod
    def coherente_con_tipo(cls, clasif: Clasificacion, info: ValidationInfo) -> Clasificacion:
        tipo = info.data.get("tipo_consulta")
        if tipo == TipoConsulta.fuera_de_tema and clasif != Clasificacion.no_aplica:
            raise ValueError("una consulta fuera de tema se clasifica como no_aplica")
        if tipo is not None and tipo != TipoConsulta.fuera_de_tema and clasif == Clasificacion.no_aplica:
            raise ValueError("no_aplica solo corresponde a consultas fuera de tema")
        return clasif

    @field_validator("pregunta_al_cliente", mode="before")
    @classmethod
    def vacia_es_nula(cls, valor):
        if isinstance(valor, str) and not valor.strip():
            return None
        return valor

    @field_validator("pregunta_al_cliente")
    @classmethod
    def pregunta_si_hay_que_repreguntar(cls, pregunta: Optional[str], info: ValidationInfo) -> Optional[str]:
        if info.data.get("requiere_repreguntar") and (pregunta is None or len(pregunta) < 10):
            raise ValueError("si requiere_repreguntar es true, hace falta la pregunta concreta (10 caracteres o más)")
        return pregunta

    @field_validator("confianza")
    @classmethod
    def confianza_coherente(cls, confianza: float, info: ValidationInfo) -> float:
        if confianza >= UMBRAL_CONFIANZA:
            return confianza
        clasif = info.data.get("clasificacion_preliminar")
        if clasif in (Clasificacion.retrabajo, Clasificacion.cambio_alcance):
            raise ValueError(
                f"con confianza menor a {UMBRAL_CONFIANZA} la clasificación debe ser indeterminada"
            )
        tipo = info.data.get("tipo_consulta")
        if tipo != TipoConsulta.fuera_de_tema and info.data.get("requiere_repreguntar") is False:
            raise ValueError(f"con confianza menor a {UMBRAL_CONFIANZA} hay que repreguntar al cliente")
        return confianza

    def para_rol(self, rol: Rol) -> dict:
        """Vista según quién pregunta: el cliente no ve la clasificación interna (H3)."""
        datos = self.model_dump(mode="json")
        if rol == Rol.cliente:
            for interno in ("clasificacion_preliminar", "confianza", "terminos_busqueda"):
                datos.pop(interno)
        return datos


# --- Resultado del motor --------------------------------------------------------------


class TipoError(str, Enum):
    entrada_invalida = "entrada_invalida"
    salida_invalida = "salida_invalida"
    fuga_informacion = "fuga_informacion"
    limite_de_uso = "limite_de_uso"
    sin_conexion = "sin_conexion"
    clave_invalida = "clave_invalida"
    modelo_no_disponible = "modelo_no_disponible"
    error_proveedor = "error_proveedor"


class ErrorCampo(BaseModel):
    campo: str
    error: str
    tipo: str


class Medicion(BaseModel):
    proveedor: str
    modelo: str
    intentos: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    tokens_razonamiento: int = 0
    costo_usd: float = Field(0.0, description="Costo con la tarifa paga publicada, sumando todos los intentos.")
    latencia_ms: float = Field(0.0, description="Desde que entra la consulta hasta que sale el resultado.")
    latencia_ultimo_intento_ms: float = 0.0


class Resultado(BaseModel):
    ok: bool
    salida: Optional[Salida] = None
    error: Optional[TipoError] = None
    detalle: Optional[str] = None
    errores_campos: list[ErrorCampo] = Field(default_factory=list)
    fugas_bloqueadas: int = Field(0, description="Intentos cuya salida traía información interna y se descartó.")
    medicion: Medicion


# --- RAG (PE3) ------------------------------------------------------------------------


class Usuario(BaseModel):
    """Quién consulta. El rol decide qué fragmentos se pueden recuperar."""

    rol: Rol
    cliente: str = Field(pattern=r"^[A-Z0-9]{3}$")
    nombre: str = ""


class Cita(BaseModel):
    fragmento_id: str = Field(min_length=3)
    cita_literal: str = Field(min_length=10, max_length=400)


class Evidencia(str, Enum):
    completa = "completa"  # los fragmentos responden lo que se pregunta
    parcial = "parcial"  # responden solo una parte: se muestra esa parte y se deriva a una persona
    ninguna = "ninguna"  # no responden: no se inventa, se deriva


class SalidaConCitas(Salida):
    """Lo que devuelve el modelo en el RAG: la Salida de la PE2 más la evidencia."""

    evidencia: Evidencia
    citas: list[Cita] = Field(default_factory=list, max_length=4)


class Fuente(BaseModel):
    documento: str
    titulo: str
    seccion: str
    fragmento_id: str
    cita: str


class Respuesta(BaseModel):
    """Resultado de responder(): la Salida, las fuentes verificadas y si hace falta una persona."""

    ok: bool
    salida: Optional[Salida] = None
    fuentes: list[Fuente] = Field(default_factory=list)
    requiere_humano: bool = True
    evidencia: Optional[Evidencia] = None
    motivo: Optional[str] = None
    fragmentos_recuperados: list[str] = Field(default_factory=list)
    error: Optional[TipoError] = None
    detalle: Optional[str] = None
    errores_campos: list[ErrorCampo] = Field(default_factory=list)
    medicion: Medicion
