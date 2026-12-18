# Dados locais do RePoE

Para importar o catálogo completo de itens craftáveis do Path of Exile 1, coloque os arquivos JSON exportados do [RePoE](https://github.com/brather1ng/RePoE) nesta pasta:

- `data/repoe/base_items.json`
- `data/repoe/mods.json`
- `data/repoe/stat_translations.json`

Em seguida, execute na raiz do projeto:

```bash
python scripts/import_repoe.py
```

O script lerá os arquivos de `data/repoe/` e regenerará:
- `schemas/catalog_index.json`
- `schemas/bases.json`
- `schemas/mods/<item_class_slug>.json`
