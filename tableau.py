import logging
import tableauserverclient as TSC

log = logging.getLogger(__name__)


def authenticate(server_url: str, site_id: str, token_name: str, token_value: str) -> TSC.Server:
    """Sign in to Tableau Server and return authenticated server object."""
    server = TSC.Server(server_url, use_server_version=True)
    auth = TSC.PersonalAccessTokenAuth(token_name, token_value, site_id=site_id)
    try:
        server.auth.sign_in(auth)
    except Exception as e:
        log.error("Authentication failed: %s", e)
        raise
    log.info("Authenticated to %s (site: %s)", server_url, site_id or "default")
    return server


def get_site_name(server: TSC.Server) -> str:
    """Return the display name of the currently signed-in site."""
    try:
        site = server.sites.get_by_id(server.site_id)
        return site.name
    except Exception:
        return server.site_id or "default"


def fetch_all_workbooks(server: TSC.Server) -> list:
    """Return all workbooks on the current site using automatic pagination."""
    workbooks = list(TSC.Pager(server.workbooks))
    log.info("Found %d workbooks", len(workbooks))
    return workbooks


_LINEAGE_QUERY = """
query WorkbookLineage($luid: String!) {
  workbooksConnection(filter: { luidWithin: [$luid] }) {
    nodes {
      name
      projectName
      luid
      sheetsConnection {
        nodes {
          name
          upstreamFields {
            name
            description
            __typename
            datasource { name }
            ... on ColumnField { role }
            ... on CalculatedField { role formula }
            upstreamTables {
              name
              schema
              connectionType
              database {
                connectionType
                ... on DatabaseServer { hostName port }
              }
            }
          }
        }
      }
    }
  }
}
"""


def _workbook_url(server_url: str, site_id: str, workbook_id: str) -> str:
    if site_id:
        return f"{server_url}/#/site/{site_id}/workbooks/{workbook_id}"
    return f"{server_url}/#/workbooks/{workbook_id}"


def fetch_workbook_lineage(
    server: TSC.Server,
    workbook,
    server_url: str,
    site_id: str,
    site_name: str,
) -> list[dict]:
    """Query Metadata API and return lineage rows for a single workbook."""
    log.info("Processing workbook: %s (project: %s)", workbook.name, workbook.project_name)

    try:
        result = server.metadata.query(_LINEAGE_QUERY, variables={"luid": workbook.id})
    except Exception as e:
        log.error("GraphQL query failed for workbook %s: %s", workbook.name, e)
        return []

    nodes = (result.get("data") or {}).get("workbooksConnection", {}).get("nodes", [])
    if not nodes:
        log.warning("No metadata returned for workbook: %s", workbook.name)
        return []

    wb_node = nodes[0]
    wb_url = _workbook_url(server_url, site_id, workbook.id)
    base = {
        "server_url": server_url,
        "site_id": site_id,
        "site_name": site_name,
        "workbook_id": workbook.id,
        "workbook_url": wb_url,
        "workbook": workbook.name,
        "project": workbook.project_name or "",
    }

    sheets = wb_node.get("sheetsConnection", {}).get("nodes", [])
    if not sheets:
        log.warning("Workbook has no sheets: %s", workbook.name)
        return []

    rows = []
    for sheet in sheets:
        sheet_name = sheet["name"]
        fields = sheet.get("upstreamFields", [])

        if not fields:
            log.warning("Sheet has no upstream fields: %s / %s", workbook.name, sheet_name)
            continue

        log.info("  Sheet: %s — %d fields used", sheet_name, len(fields))

        for field in fields:
            datasource_name = (field.get("datasource") or {}).get("name", "")
            field_type = field.get("__typename", "")
            field_role = field.get("role", "")
            field_description = field.get("description") or ""
            field_formula = field.get("formula") or ""
            tables = field.get("upstreamTables") or []

            if not tables:
                log.warning("Field '%s' has no upstream tables in sheet '%s'", field["name"], sheet_name)
                rows.append({
                    **base,
                    "sheet": sheet_name,
                    "datasource": datasource_name,
                    "db_type": "", "server": "", "port": "",
                    "schema": "", "table": "",
                    "field_name": field["name"],
                    "field_description": field_description,
                    "field_formula": field_formula,
                    "field_type": field_type,
                    "field_role": field_role,
                })
                continue

            for table in tables:
                db = table.get("database") or {}
                rows.append({
                    **base,
                    "sheet": sheet_name,
                    "datasource": datasource_name,
                    "db_type": table.get("connectionType") or db.get("connectionType", ""),
                    "server": db.get("hostName", ""),
                    "port": str(db.get("port", "") or ""),
                    "schema": table.get("schema", ""),
                    "table": table.get("name", ""),
                    "field_name": field["name"],
                    "field_description": field_description,
                    "field_formula": field_formula,
                    "field_type": field_type,
                    "field_role": field_role,
                })

    return rows
