# RMS · María #27, #28, #29 (solo local, nada subido)
Rama `feat/rms-maria-informes` (worktree ~/worktrees/custom-rms-informes, desde origin/19.0). BD de prueba: `rms_informes_20261201`
(copia de rms_conta_20261201; original intacta) + inventario de sandbox importado con `~/orchestrator/planes/rms-inventario-copy`.

```
D=rms_informes_20261201; S=scripts/rms_maria_informes
docker exec -i odoo_19-odoo-1 odoo shell -d $D --no-http < $S/verificar_traspasos.py   # #29, rollback, 16/16
docker exec -i -e APPLY=1 odoo_19-odoo-1 odoo shell -d $D --no-http < $S/aplicar.py    # #27: crea la instancia MIS (2.ª vez: 0 cambios)
docker exec -i odoo_19-odoo-1 odoo shell -d $D --no-http < $S/verificar.py              # #27+#28, rollback, 13/13
```
Resultados guardados en `resultados/`. Detalle y preguntas: ~/orchestrator/planes/rms-maria-informes.md

Nota entorno local: `mis_builder`/`mis_builder_budget` no están enlazados en /opt/odoo/auto/addons del contenedor porque
`odoo/custom/src/addons.yaml` (proyecto Doodba local) no incluye `mis-builder: ["*"]` (el repo está aggregated en src/). Local: `ln -s` dentro del contenedor.
