---
titulo: Documento de alcance de la implementación
tipo: alcance
fecha: 2026-02-27
roles: consultor, cliente
---
# Documento de alcance de la implementación de Odoo

## Objetivo
Implementar Odoo 18 en Distribuidora Las Acequias para ordenar ventas mayoristas, stock en dos depósitos, facturación electrónica y cobranzas de cuenta corriente. La puesta en marcha se fijó para el 1 de abril de 2026 y el soporte continuo empieza al día siguiente.

## Módulos incluidos
- Ventas con listas de precios por canal (mayorista, minorista y distribuidores del interior).
- Inventario con dos depósitos: Godoy Cruz (principal) y Luján de Cuyo.
- Facturación electrónica con los comprobantes A y B y notas de crédito.
- Cuenta corriente de clientes con límite de crédito por cliente.
- Cobranzas con recibos, retenciones sufridas y conciliación bancaria del Banco Nación.

## Reportes incluidos
Se entregan cinco reportes a medida, identificados con un código:
- REP-VEN-01: ventas por canal y por mes.
- REP-STK-03: stock valorizado por depósito.
- REP-COB-07: cobranzas por vendedor, con el detalle de recibos y retenciones de cada vendedor en el período elegido.
- REP-CC-02: antigüedad de saldos de cuenta corriente.
- REP-FAC-04: libro de IVA ventas.
Cualquier otro reporte se cotiza aparte como cambio de alcance.

## Exclusiones
No forman parte de esta implementación: la integración con tiendas en línea, la liquidación de sueldos, la producción y el fraccionamiento, y cualquier desarrollo para dispositivos móviles.

## Criterio de aceptación
Cada módulo se acepta con una prueba guiada junto al referente de la empresa. Lo que se acepta y después deja de funcionar por un error de configuración o de desarrollo de Wansoft se corrige sin cargo durante el soporte.
