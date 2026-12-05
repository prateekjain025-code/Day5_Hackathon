"""Azure adapters (Step 6): raw documents + graph snapshots in Blob Storage; adjacency lists and
vector embeddings in Cosmos DB partitioned by /hospital_tenant_id (DiskANN vector policy).
NOT exercised locally (no Azure subscription during the hackathon build) - see README 'Verification status'."""
import io
import pickle

from src.config import settings


class AzureBlobStore:
    """Same interface as LocalBlobStore (+ snapshot upload). Container layout: raw/<tenant>/<file>, snapshots/<tenant>.pkl"""

    def __init__(self, conn: str | None = None, container: str = "clinical-docs"):
        from azure.storage.blob import BlobServiceClient
        self.c = BlobServiceClient.from_connection_string(conn or settings.azure_storage_connection_string).get_container_client(container)

    def tenants(self) -> list[str]:
        return sorted({b.name.split("/")[1] for b in self.c.list_blobs(name_starts_with="raw/")})

    def list(self, tenant: str) -> list[str]:
        return sorted(b.name.split("/", 2)[2] for b in self.c.list_blobs(name_starts_with=f"raw/{tenant}/"))

    def read(self, tenant: str, name: str) -> bytes:
        return self.c.download_blob(f"raw/{tenant}/{name}").readall()

    def save_snapshot(self, tenant: str, snapshot: dict):
        self.c.upload_blob(f"snapshots/{tenant}.pkl", io.BytesIO(pickle.dumps(snapshot)), overwrite=True)

    def load_snapshot(self, tenant: str) -> dict | None:
        try:
            return pickle.loads(self.c.download_blob(f"snapshots/{tenant}.pkl").readall())
        except Exception:
            return None


class CosmosGraphStore:
    """Entity-relation adjacency lists + embeddings, partition key /hospital_tenant_id (point reads are
    tenant-scoped: read_item(id, partition_key=tenant))."""

    VECTOR_POLICY = {"vectorEmbeddings": [{"path": "/embedding", "dataType": "float32", "dimensions": 768, "distanceFunction": "cosine"}]}
    INDEXING = {"indexingMode": "consistent", "vectorIndexes": [{"path": "/embedding", "type": "diskANN"}]}

    def __init__(self, db: str = "graphrag"):
        from azure.cosmos import CosmosClient, PartitionKey
        cl = CosmosClient(settings.cosmos_endpoint, settings.cosmos_key)
        self.db = cl.create_database_if_not_exists(db)
        self.nodes = self.db.create_container_if_not_exists("nodes", PartitionKey("/hospital_tenant_id"),
                                                            vector_embedding_policy=self.VECTOR_POLICY, indexing_policy=self.INDEXING)
        self.edges = self.db.create_container_if_not_exists("edges", PartitionKey("/hospital_tenant_id"))
        self.telemetry = self.db.create_container_if_not_exists("telemetry", PartitionKey("/hospital_tenant_id"), default_ttl=60 * 60 * 24 * 30)

    def save(self, tg):
        ix = dict(zip(tg.ix["entity"].ids, tg.ix["entity"].vecs))
        for nid, d in tg.g.nodes(data=True):
            self.nodes.upsert_item({"id": nid, "hospital_tenant_id": tg.tenant, **d, "embedding": ix[nid].tolist()})
        for eid, e in tg.edges.items():
            self.edges.upsert_item({"id": eid, "hospital_tenant_id": tg.tenant, **e})

    def neighbors(self, tenant: str, node_id: str) -> list[dict]:
        q = "SELECT * FROM e WHERE e.hospital_tenant_id=@t AND (e.head=@n OR e.tail=@n)"
        return list(self.edges.query_items(q, parameters=[{"name": "@t", "value": tenant}, {"name": "@n", "value": node_id}],
                                           partition_key=tenant))

    def vector_search(self, tenant: str, qvec, k: int = 8) -> list[dict]:
        q = f"SELECT TOP {k} c.id, VectorDistance(c.embedding, @v) AS score FROM c WHERE c.hospital_tenant_id=@t ORDER BY VectorDistance(c.embedding, @v)"
        return list(self.nodes.query_items(q, parameters=[{"name": "@v", "value": [float(x) for x in qvec]}, {"name": "@t", "value": tenant}],
                                           partition_key=tenant))

    def write_trace(self, trace: dict):
        self.telemetry.upsert_item({"id": trace["trace_id"], "hospital_tenant_id": trace.get("tenant", "unknown"), **trace})
