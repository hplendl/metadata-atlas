# Metadata Atlas

Catalog the applications, web maps, feature and map services, and servers in an ArcGIS enterprise — then show what depends on what, how complete the metadata is, and when each dependency reaches end of support.

The crawler is read-only by default. Metadata writes are dry-run unless you pass `--apply`.

![Metadata Atlas report](docs/screenshot.png)

The screenshot is the sample report built from public Esri endpoints ([ArcGIS Online](https://www.arcgis.com) and [SampleServer6](https://sampleserver6.arcgisonline.com/arcgis/rest/services)), generated on 2026-11-29.

## Video walkthrough

A 4-minute narrated overview of what Metadata Atlas does and the steps to use it.

- [Watch the video on GitHub](https://github.com/hplendl/metadata-atlas/blob/main/docs/video/Metadata_Atlas_Explainer.mp4)
- [MP4](docs/video/Metadata_Atlas_Explainer.mp4)
- [MP3](docs/video/Metadata_Atlas_Explainer.mp3)
- [Transcript](docs/video/transcript.md)

## Features

- **Crawl** Portal / ArcGIS Online items (Web Mapping Applications, Experience Builder, Dashboards, Web Maps, Feature / Map / Image service items) and ArcGIS Server directories (folders, services, layers). With admin access, also machines, versions, and registered data stores.
- **Dependency graph** from apps and dashboards to web maps, to layers and service URLs, to the hosting server, and (when visible) to a registered database or folder and the machine it runs on. Experience Builder and Dashboard data sources, and services used directly by apps, are included.
- **Broken-link flags** for dead URLs, deleted or inaccessible items, and HTTP vs HTTPS mismatches.
- **Lifecycle rollup.** Each node can carry an official end-of-support date. The report also shows the *earliest* EOL among everything that node depends on, so an app surfaces the soonest date in its chain.
- **Unsupported pairings.** ArcGIS Enterprise system requirements are used to flag OS and database combinations that Esri does not list as supported (for example Enterprise 10.9.1 on Windows Server 2025).
- **Metadata completeness**, with four required fields counted first: **Last update**, **Data owner**, **Source**, and **Purpose of data**. A gap CSV is ready to edit. `atlas suggest` drafts purpose, source, tags, and summaries for review. `atlas apply` writes the edited CSV back to item info and to ArcGIS-format metadata XML, dry-run unless you pass `--apply`.
- **Segment tags** (ElecDist, ElecTrans, GasDist, GasTrans, Fiber, Shared) from configurable keyword and folder rules — useful for electric, gas, and fiber utility datasets, or any similar split.
- **Standalone HTML report** with a searchable table, per-item uses / used-by, a lifecycle column, and an interactive graph. The graph library is inlined, so the file works offline.
- **Multiple environments** in one YAML config (dev / test / prod, or a public sample).

## Quick start

Python 3.10 or later. No ArcPy.

```bash
git clone https://github.com/hplendl/metadata-atlas.git
cd metadata-atlas
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .

# Public sample, no credentials
atlas crawl --config config.example.yaml --env sample --out out --report
```

Open `out/report.html` in a browser. That run writes `graph.json`, `nodes.csv`, `edges.csv`, `gaps.csv`, and `suggestions.csv` as well.

Against your own Portal or Server, copy `config.example.yaml` to `config.yaml`, point the `dev` / `test` / `prod` entries at your URLs, and keep secrets out of the file:

```bash
export ATLAS_USERNAME="your-user"
export ATLAS_PASSWORD="your-password"
# or: export ATLAS_TOKEN="..." / ATLAS_API_KEY="..."
atlas crawl --config config.yaml --env dev --out out --report
```

If no environment variables are set, `atlas crawl --prompt` will ask for a username and password. Anonymous access is used when nothing is provided.

## Commands

| Command | What it does |
| --- | --- |
| `atlas crawl -c config.yaml -e prod -o out` | Discover items and services (read-only) and write the graph and CSV tables |
| `atlas crawl ... --report` | Also write `report.html`, `gaps.csv`, and `suggestions.csv` |
| `atlas report -g out/graph.json -o out/report.html` | Rebuild the HTML report |
| `atlas gaps -g out/graph.json -o out/gaps.csv` | Export a metadata gap CSV, including the four required fields |
| `atlas suggest -g out/graph.json -o out/suggestions.csv` | Draft purpose, source, summary, and tags; every row is marked `needs_review` |
| `atlas apply --csv out/gaps.csv -c config.yaml -e prod` | Print a diff only (default) |
| `atlas apply --csv out/gaps.csv -c config.yaml -e prod --apply` | Write item info and metadata XML |

## Safety

- Discovery uses GET requests only. The crawler never updates an item.
- `atlas apply` is **dry-run by default**. It prints a field-level diff and exits. Nothing is written until you add `--apply`.
- `atlas apply` refuses to run against the packaged `sample` environment (anonymous public endpoints).
- Suggestions are never applied automatically, including drafts produced when `ATLAS_LLM_API_KEY` is set.
- Tokens, passwords, and API keys are read from the environment or a prompt. They are stripped from recorded URLs and must not be committed. See `.env.example`.

## Required metadata fields

Every catalog item is scored on **Last update**, **Data owner**, **Source**, and **Purpose of data**, plus the usual item-info fields (summary, description, tags, credits, access information, license, thumbnail, owner, and segment). Missing required fields appear in the completeness score, the missing-field list, the gap CSV, and the HTML report.

| Field | How it is captured | Written to ArcGIS metadata XML as |
| --- | --- | --- |
| **Last update** | Item `modified` date and, when the service exposes it, `editingInfo.lastEditDate`. Both dates are stored; the combined column is the later of the two. | `mdDateSt` and `dataIdInfo/idCitation/date/reviseDate` |
| **Data owner** | Business or steward owner, *separate* from the portal item owner. Defaults from the item owner or group and is flagged `defaulted_needs_confirmation`. | `dataIdInfo/idPoC` with ISO role code `003` (owner) |
| **Source** | Lineage: source system, database, or upstream service URL. | `dqInfo/dataLineage/statement` |
| **Purpose of data** | Why the data exists or its business use. `atlas suggest` can draft this for review. | `dataIdInfo/idPurp` |

ArcGIS stores metadata in the ArcGIS metadata format. ISO 19115 content is edited in that format and can later be exported to ISO 19139 XML. The mapping above follows Esri’s documentation:

- [Set metadata options](https://pro.arcgis.com/en/pro-app/3.6/help/metadata/set-metadata-options.htm) — metadata styles, including Item Description, ISO 19115-3, ISO 19139, FGDC CSDGM, INSPIRE, and the North American Profile
- [Create ISO 19115 and ISO 19139 metadata](https://pro.arcgis.com/en/pro-app/3.6/help/metadata/create-iso-19115-and-iso-19139-metadata.htm)
- [Export metadata to a standard format](https://pro.arcgis.com/en/pro-app/3.6/help/metadata/export-metadata-to-a-standard-format.htm)
- [View and edit metadata](https://pro.arcgis.com/en/pro-app/3.6/help/metadata/view-and-edit-metadata.htm)

## Lifecycle catalog

`data/lifecycle.yaml` is a version-level end-of-support catalog. Dates are taken from the vendor’s official lifecycle pages. Each row is marked `verified` (calendar date printed on the official page), `derived` (computed from a formula printed on that page), `month` (year and month only), or `unverified` (in scope, but no official date was confirmed). The catalog never invents a date.

Layers covered:

- ArcGIS Enterprise, and the components that share its life cycle (Portal for ArcGIS, ArcGIS Server, ArcGIS Data Store, ArcGIS Web Adaptor)
- ArcGIS Pro and ArcMap / ArcGIS Desktop
- Windows Server
- SQL Server, Oracle Database, PostgreSQL / PostGIS, SAP HANA
- .NET and .NET Framework, Java / Oracle JDK, Python
- IIS and Apache Tomcat
- Web browsers (noted as evergreen where Esri does not pin a version)
- FME Flow / FME Server
- Microsoft ODBC Driver for SQL Server and Oracle Instant Client

`data/enterprise_requirements.yaml` records supported operating system, database, and .NET combinations from the ArcGIS Enterprise system requirements pages and is used to flag unsupported pairings.

### Esri life cycle and system requirements

- [ArcGIS Enterprise life cycle](https://support.esri.com/en-us/products/arcgis-enterprise/life-cycle) — Portal, Server, Data Store, and Web Adaptor follow the same dates as the Enterprise release
- [ArcGIS Pro life cycle](https://support.esri.com/en-us/products/arcgis-pro/life-cycle)
- [ArcMap life cycle](https://support.esri.com/en-us/products/arcmap/life-cycle)
- [ArcGIS Desktop retirement](https://www.esri.com/en-us/arcgis/products/arcgis-desktop/overview) — ArcGIS Desktop and ArcMap retired on March 1, 2026
- [ArcGIS Server 10.9.1 system requirements](https://enterprise.arcgis.com/en/system-requirements/10.9.1/windows/arcgis-server-system-requirements.htm)
- [10.9.1 requirements for SQL Server](https://enterprise.arcgis.com/en/system-requirements/10.9.1/windows/database-requirements-sqlserver.htm), [PostgreSQL](https://enterprise.arcgis.com/en/system-requirements/10.9.1/windows/database-requirements-postgresql.htm), [Oracle](https://enterprise.arcgis.com/en/system-requirements/10.9.1/windows/database-requirements-oracle.htm), and [SAP HANA](https://enterprise.arcgis.com/en/system-requirements/10.9.1/windows/database-requirements-sap-hana.htm)
- [ArcGIS Server 11.5 system requirements](https://enterprise.arcgis.com/en/system-requirements/11.5/windows/arcgis-server-system-requirements.htm)
- [12.1 requirements for SQL Server](https://enterprise.arcgis.com/en/system-requirements/12.1/windows/database-requirements-sqlserver.htm)

Other official sources cited in the YAML include Microsoft Learn lifecycle pages, the [.NET support policy](https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core), the [PostgreSQL versioning policy](https://www.postgresql.org/support/versioning/), and the [Python developer’s guide versions table](https://devguide.python.org/versions/). [endoflife.date](https://endoflife.date) is used only as a cross-check and is never the sole source of a verified date.

## Configuration

See `config.example.yaml`. Each environment can name a Portal, one or more ArcGIS Server sites, a search query, and an auth mode (`anonymous` or `token`). Segment keyword and folder rules live at the top level so they are shared across environments.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

Unit tests cover graph construction from recorded fixtures (including deleted items, dead service URLs, and HTTP vs HTTPS mismatches), earliest-EOL rollup, unsupported pairing flags, metadata scoring, and the metadata XML mapping.

The sample report in `examples/sample-report/` was produced by:

```bash
atlas crawl --config config.example.yaml --env sample --out examples/sample-report --report
```

## Limits

These need administrative access to ArcGIS Server (the Admin API) and were not exercised against a private enterprise site in the public sample run:

- GIS-server machine lists, operating system versions, and host-level inventory
- Registered data stores and enterprise databases (the usual path from a service to its connection file or geodatabase)
- Writing metadata with `atlas apply --apply`

The public sample also cannot show every lifecycle pairing: SampleServer6 does not expose an OS or database, so unsupported OS/database flags stay at zero there. Unit tests cover those flags with fixtures.

Some catalog entries (Oracle Database, SAP HANA, FME Flow, Oracle JDK, Tomcat, and several database clients) are in the YAML as in-scope products, but official calendar dates were not confirmed in this revision and are left blank rather than guessed. ArcGIS Enterprise 12.1 and 12.2 retirement dates that Esri publishes only as a formula (“Next Release + N”) are marked `derived` or `unverified` accordingly.

## License

MIT © 2026 Harry Plendl. See [LICENSE](LICENSE).

The interactive graph in the HTML report uses [vis-network](https://visjs.github.io/vis-network/) (Apache-2.0), vendored under `vendor/`.
