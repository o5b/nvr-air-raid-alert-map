# Sources, coverage and licensing

[English](../README.md) · [Українська](../README.ua.md) · [Русский](../README.ru.md)

The [MIT license](../LICENSE) applies to this project's software and original documentation. It does not relicense third-party data, photos or external programs. The monitor photograph is provided for documentation; the three camera feeds were removed and replaced by drawings. The demo images use synthetic statuses. Neither the photograph nor the demo images show current conditions.

## Alert data

[Tryvoha.online](https://tryvoha.online/) provides the [API and usage terms][1]. The provider credits its data and graphics under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This project transforms the region catalogue into a lookup table, matches reports to administrative areas and draws its own frames. Retain attribution to Tryvoha.online when reusing the data.

The program fetches public alert statuses over HTTPS about every 35 seconds. It does not fetch camera video. It checks the reported number of entries, the timestamps and the provider’s `stale` flag. When both `updated_at` and `source_updated_at` are present, the earlier timestamp determines expiry. Invalid or stale responses hide the previous statuses. The application is not an official warning service.

## Boundaries

Source: State Scientific Production Enterprise “Kartographia”; processing by OCHA Ukraine. The [Ukraine COD-AB dataset on HDX][7] lists [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). The [simplified boundary layer][4] is derived from COD-AB. No United Nations endorsement or acceptance of boundaries, names or designations is implied.

The bundled [map package](../data/ukraine-raion-map.json) uses simplified oblast and district polygons and community centroids. Coordinates are rounded, attributes are reduced, and catalogue entries are linked by administrative identity. A community dot represents an administrative area, not a threat location. If a name cannot be matched uniquely, the renderer marks uncertainty instead of guessing. This also means that not every area has coverage.

The exact inputs are recorded under `sources` in the JSON:

- [Tryvoha region catalogue](https://tryvoha.online/api/v1/regions)
- [OCHA community layer](https://gis.unocha.org/server/rest/services/Hosted/cod_ab_ukr/FeatureServer/6)
- [OCHA oblasts](https://gis.unocha.org/server/rest/services/Hosted/UKR_Simplified_Boundaries/FeatureServer/1)
- [OCHA districts](https://gis.unocha.org/server/rest/services/Hosted/UKR_Simplified_Boundaries/FeatureServer/2)

## Rebuilding the geographical data

Not required for installation. Run from the project root. The builder fetches the public catalogue and geography, not current alert records:

```bash
python3 scripts/build_raion_data.py --output candidate-map.json
```

The upstream catalogue can change. Inspect the counts, renamed districts and ambiguous matches before replacing the bundled file. Review changes to coverage tests rather than accepting new totals automatically. Do not replace data while the publisher is running.

<!--
Sources:
-->

[1]: https://tryvoha.online/api
[4]: https://gis.unocha.org/portal/sharing/rest/content/items/266e2971c7244ddb9a6c4167623db4c5?f=json
[7]: https://data.humdata.org/api/3/action/package_show?id=cod-ab-ukr
