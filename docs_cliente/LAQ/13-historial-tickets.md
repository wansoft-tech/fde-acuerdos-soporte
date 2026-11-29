---
titulo: Historial de tickets de soporte (abril a agosto de 2026)
tipo: historial_tickets
fecha: 2026-08-29
roles: consultor, cliente
---
# Historial de tickets de soporte, abril a agosto de 2026

Resumen de los tickets cerrados. El detalle de los tickets 4512 y 4537 está en su propio documento.

## Ticket 4388: pedido bloqueado por límite de crédito
Un cliente del canal mayorista no podía cargar pedidos. Tenía el límite de crédito excedido y el aviso DEV-147 había llegado al vendedor. Administración liberó el pedido. Sin cambios en el sistema.

## Ticket 4402: lista de precios con códigos repetidos
La importación de la lista de precios de mayo rechazó la planilla porque tenía códigos de producto repetidos. Se corrigió la planilla y se volvió a importar con DEV-131.

## Ticket 4419: caja cerrada del aceite de 5 litros
Un vendedor cargó bidones sueltos de aceite de oliva de 5 litros. El sistema lo rechazó porque ese producto se vende por caja cerrada. Se explicó la regla al vendedor.

## Ticket 4433: tope de unidades en aceite de 500 ml
Un cliente minorista pidió 30 botellas de aceite de oliva de 500 ml y el pedido quedó en 24. Es el tope configurado para minoristas. Sin cambios.

## Ticket 4461: lote en el remito de vinos
Un remito de vino malbec reserva salió sin número de lote. El depósito no había cargado el lote en la recepción. Se cargó y se reimprimió el remito.

## Ticket 4478: secuencia de remitos de Luján de Cuyo
Los remitos del segundo depósito usaban la numeración del depósito principal. Se activó la secuencia separada CFG-210.

## Ticket 4490: retenciones en el reporte de cobranzas
Un vendedor no veía las retenciones en su reporte de cobranzas. Estaba filtrando por fecha de factura en vez de fecha de recibo. Se explicó el filtro de REP-COB-07.

## Ticket 4555: saldo anterior después de la actualización de agosto
Después de la actualización de agosto, las facturas de cuenta corriente dejaron de mostrar el saldo anterior al pie. La configuración CFG-214 se había aceptado en mayo. Se clasificó como retrabajo y se corrigió.
