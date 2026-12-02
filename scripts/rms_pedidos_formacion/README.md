# Pedidos de compra de FORMACIÓN (RMS)

`crear_pedidos.py` crea (idempotente) los pedidos de compra de los que proceden las
facturas modelo de formación (3KW 4385, Luminex 4379, DiGiCo 4412, Meyer 4407),
los confirma (recepción creada, sin validar) y comprueba importes contra la factura.
Marca: `origin = "FORMACIÓN pedido RMS <n.º>"` y nota «FORMACIÓN».

Modos (`MODE` lo antepone el runner): `check` (todo con rollback), `apply`, `status`, `revert`.
Local: `./run_local.sh <BD> <modo> [id_tercero_Meyer]`. Meyer solo se crea si se indica
el tercero (hay tres candidatos «MEYER SOUND LAB…» y el extracomunitario está archivado).
`revert` borra solo los pedidos FORMACIÓN sin factura ni recepción validada.
Nota: `check` consume números de la secuencia de pedidos aunque haga rollback.
