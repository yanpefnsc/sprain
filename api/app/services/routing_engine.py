import re
import time
import json
import asyncpg
from typing import Dict, Any, Optional, Tuple
from types import SimpleNamespace
from app.services.infraestrutura_viaria import SELECT_PONTOS, avaliar_ponto, resumir_rota, LIMITES

_TENANT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

class RoutingEngine:
    _cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
    _cache_ttl_seconds: float = 300.0
    _max_cache_size: int = 5000

    @classmethod
    def _make_cache_key(cls, orig_lon: float, orig_lat: float, dest_lon: float, dest_lat: float, profile: str, rain_mm: float, tipo_veiculo: str, tenant_id: str = "global") -> str:
        return f"{tenant_id}:{round(orig_lon, 5)}:{round(orig_lat, 5)}_{round(dest_lon, 5)}:{round(dest_lat, 5)}_{profile}_{round(rain_mm, 1)}_{tipo_veiculo}"

    @classmethod
    def _get_from_cache(cls, key: str) -> Optional[Dict[str, Any]]:
        agora = time.time()
        if key in cls._cache:
            timestamp, data = cls._cache[key]
            if agora - timestamp < cls._cache_ttl_seconds:
                return data
            del cls._cache[key]
        return None

    @classmethod
    def _set_cache(cls, key: str, data: Dict[str, Any]):
        if len(cls._cache) >= cls._max_cache_size:
            antigos = sorted(cls._cache.keys(), key=lambda k: cls._cache[k][0])[:500]
            for k in antigos:
                cls._cache.pop(k, None)
        cls._cache[key] = (time.time(), data)

    @classmethod
    async def compute_route(
        cls,
        conn: asyncpg.Connection,
        orig_lon: float,
        orig_lat: float,
        dest_lon: float,
        dest_lat: float,
        profile: str = "FASTEST",
        rain_mm: float = 0.0,
        tipo_veiculo: str = "VUC",
        tenant_id: str = "global",
        blocked_edge_ids: Optional[list[int]] = None,
        vehicle_dimensions: Optional[dict] = None,
        infra_context: Optional[dict] = None,
    ) -> Optional[Dict[str, Any]]:
        if not _TENANT_ID_RE.match(tenant_id):
            raise ValueError("tenant_id invalido para consulta de roteamento.")

        if infra_context is not None and "pontos" in infra_context:
            pontos = infra_context["pontos"]
        else:
            pontos = await conn.fetch(SELECT_PONTOS, tenant_id)
        if vehicle_dimensions:
            tipo_veiculo = "CARRETA_5_EIXOS" if vehicle_dimensions["eixos"] >= 5 else ("TRUCK_3_EIXOS" if vehicle_dimensions["eixos"]>=3 else "VUC")
        veiculo = SimpleNamespace(**vehicle_dimensions) if vehicle_dimensions else None
        
        restritos = [p["id_trecho"] for p in pontos if p["tipo"] == "PONTE" and (
            veiculo is None or avaliar_ponto(p, veiculo)["status"] == "BLOQUEADO"
        )]
        
        if infra_context is not None and "limites" in infra_context:
            limites_malha = infra_context["limites"]
        else:
            limites_malha = await conn.fetch("SELECT t.id_trecho,t.limites_malha FROM trechos_osm t WHERE (t.tenant_malha IS NULL OR t.tenant_malha=$1) AND t.limites_malha IS NOT NULL AND t.limites_malha<>'{}'::jsonb AND (t.importacao_malha_id IS NULL OR EXISTS(SELECT 1 FROM malha_importacoes m WHERE m.id=t.importacao_malha_id AND m.ativo))", tenant_id)
        
        for trecho in limites_malha:
            limites = json.loads(trecho["limites_malha"])
            if not vehicle_dimensions or any(vehicle_dimensions[medida] > limites[limite] for medida,limite in LIMITES.items() if limite in limites):
                restritos.append(trecho["id_trecho"])
        
        alertas = await conn.fetch("""
            SELECT trechos_afetados, confianca, status_evento 
            FROM alertas_operacionais 
            WHERE expiracao_em > now() 
              AND status_evento != 'DESCARTADO'
              AND (tenant_id = $1 OR escopo = 'GLOBAL' OR tenant_id = 'GLOBAL')
        """, tenant_id)
        for a in alertas:
            if a["status_evento"] == "CONFIRMADO":
                restritos.extend(a["trechos_afetados"])

        blocked_edge_ids = (blocked_edge_ids or []) + restritos
        cache_key = cls._make_cache_key(orig_lon, orig_lat, dest_lon, dest_lat, profile, rain_mm, tipo_veiculo, tenant_id)
        blocked_edge_ids = sorted(set(int(edge) for edge in (blocked_edge_ids or [])))
        cache_key += ":blocked=" + ",".join(str(edge) for edge in blocked_edge_ids)
        cache_key += ":dimensions=" + json.dumps(vehicle_dimensions, sort_keys=True)

        # Inclui os alertas incertos ativos na chave para evitar rotas desatualizadas.
        assinatura_alertas_incertos = sorted(
            (
                tuple(sorted(int(edge) for edge in (a["trechos_afetados"] or []))),
                round(float(a["confianca"] or 0.0), 6),
            )
            for a in alertas
            if a["status_evento"] == "INCERTO"
        )
        cache_key += ":alertas_incerto=" + json.dumps(assinatura_alertas_incertos)
        
        cached_result = cls._get_from_cache(cache_key)
        if cached_result is not None:
            return {**cached_result, "infraestrutura": {**cached_result["infraestrutura"], **resumir_rota(pontos, cached_result["ids_trechos"], vehicle_dimensions)}}

        vert_query = "SELECT v.id, ST_DWithin(ST_Transform(v.the_geom,4326)::geography, ST_SetSRID(ST_Point($1,$2),4326)::geography,150) AS coberto FROM trechos_osm_vertices_pgr v WHERE EXISTS (SELECT 1 FROM trechos_osm t WHERE (t.source=v.id OR t.target=v.id) AND (t.tenant_malha IS NULL OR t.tenant_malha=$3) AND (t.importacao_malha_id IS NULL OR EXISTS(SELECT 1 FROM malha_importacoes m WHERE m.id=t.importacao_malha_id AND m.ativo))) ORDER BY v.the_geom <-> ST_Transform(ST_SetSRID(ST_Point($1, $2), 4326), 31983) LIMIT 1;"
        origem = await conn.fetchrow(vert_query, orig_lon, orig_lat, tenant_id)
        destino = await conn.fetchrow(vert_query, dest_lon, dest_lat, tenant_id)
        if not origem or not destino or not origem["coberto"] or not destino["coberto"]:
            return None
        orig_vert, dest_vert = origem["id"], destino["id"]

        if not orig_vert or not dest_vert or orig_vert == dest_vert:
            return None

        fator_chuva = min(1.0, rain_mm / 100.0)

        if profile == "SAFEST":
            cost_sql = f"CASE WHEN (COALESCE(t.ivi_score, 0.0) * (0.6 + 0.6 * {fator_chuva})) >= 80.0 THEN t.length * 80.0 WHEN (COALESCE(t.ivi_score, 0.0) * (0.6 + 0.6 * {fator_chuva})) >= 60.0 THEN t.length * 15.0 ELSE t.length * (1.0 + (COALESCE(t.ivi_score, 0.0) / 10.0)) END"
        elif profile == "BALANCED":
            cost_sql = f"t.length * (1.0 + ((COALESCE(t.ivi_score, 0.0) * (0.5 + 0.5 * {fator_chuva})) / 20.0))"
        elif profile == "SHORTEST":
            cost_sql = "t.length"
        else:
            cost_sql = "t.length / CASE WHEN t.highway IN ('primary', 'trunk') THEN 40.0 WHEN t.highway IN ('secondary', 'tertiary') THEN 30.0 ELSE 20.0 END"

        empresa_sql = "'" + tenant_id.replace("'", "''") + "'"
        if any(a["status_evento"] == "INCERTO" for a in alertas):
            penalidade_alerta = f" * (1.0 + COALESCE((SELECT MAX(a.confianca) * 10.0 FROM alertas_operacionais a WHERE a.expiracao_em > now() AND a.status_evento = 'INCERTO' AND (a.tenant_id = {empresa_sql} OR a.escopo = 'GLOBAL' OR a.tenant_id = 'GLOBAL') AND t.id_trecho = ANY(a.trechos_afetados)), 0.0))"
            cost_sql += penalidade_alerta

        restricao = ""
        if tipo_veiculo in ["TRUCK_3_EIXOS", "CARRETA_5_EIXOS"]:
            restricao = " * CASE WHEN t.highway IN ('residential', 'living_street', 'unclassified', 'track') THEN 25.0 ELSE 1.0 END"

        filtro_bloqueios = ""
        if blocked_edge_ids:
            filtro_bloqueios = " AND t.id_trecho NOT IN (" + ",".join(str(edge) for edge in blocked_edge_ids) + ")"
        empresa_sql = "'" + tenant_id.replace("'", "''") + "'"
        
        arestas_sql = f"SELECT t.id_trecho AS id, t.source::bigint, t.target::bigint, CASE WHEN t.sentido='INVERSO' THEN -1 ELSE (({cost_sql}){restricao})::float END AS cost, CASE WHEN t.sentido='DIRETO' THEN -1 ELSE (({cost_sql}){restricao})::float END AS reverse_cost FROM trechos_osm t WHERE t.source IS NOT NULL AND t.target IS NOT NULL AND (t.tenant_malha IS NULL OR t.tenant_malha={empresa_sql}) AND (t.importacao_malha_id IS NULL OR EXISTS(SELECT 1 FROM malha_importacoes m WHERE m.id=t.importacao_malha_id AND m.ativo)){filtro_bloqueios}"

        pgr_query = "SELECT r.seq, r.node, r.edge, r.cost, t.id_trecho, t.name, t.length, t.highway, t.classe_declividade, t.ivi_score, t.sentido, t.limites_malha, t.fonte_malha, t.limites_verificado_em, t.limites_valido_ate, ST_AsGeoJSON(ST_Transform(t.geom, 4326)) AS geojson FROM pgr_dijkstra($3::text, $1::bigint, $2::bigint, true) r LEFT JOIN trechos_osm t ON t.id_trecho = r.edge WHERE r.edge != -1 ORDER BY r.seq;"

        rows = await conn.fetch(pgr_query, int(orig_vert), int(dest_vert), arestas_sql)
        if not rows:
            raio_ajuste_m = 75.0
            vert_alt = "SELECT v.id, ST_Distance(ST_Transform(v.the_geom,4326)::geography, ST_SetSRID(ST_Point($1,$2),4326)::geography) AS distancia_m FROM trechos_osm_vertices_pgr v WHERE EXISTS (SELECT 1 FROM trechos_osm t WHERE (SENTIDO_OK) AND (t.tenant_malha IS NULL OR t.tenant_malha=$3) AND (t.importacao_malha_id IS NULL OR EXISTS(SELECT 1 FROM malha_importacoes m WHERE m.id=t.importacao_malha_id AND m.ativo))) ORDER BY v.the_geom <-> ST_Transform(ST_SetSRID(ST_Point($1, $2), 4326), 31983) LIMIT 5;"
            saida = "(t.source=v.id AND t.sentido IS DISTINCT FROM 'INVERSO') OR (t.target=v.id AND t.sentido IS DISTINCT FROM 'DIRETO')"
            entrada = "(t.target=v.id AND t.sentido IS DISTINCT FROM 'INVERSO') OR (t.source=v.id AND t.sentido IS DISTINCT FROM 'DIRETO')"
            alt_origem = await conn.fetch(vert_alt.replace("SENTIDO_OK", saida), orig_lon, orig_lat, tenant_id)
            alt_destino = await conn.fetch(vert_alt.replace("SENTIDO_OK", entrada), dest_lon, dest_lat, tenant_id)
            dist_origem = {int(r["id"]): float(r["distancia_m"]) for r in alt_origem if float(r["distancia_m"]) <= raio_ajuste_m}
            dist_destino = {int(r["id"]): float(r["distancia_m"]) for r in alt_destino if float(r["distancia_m"]) <= raio_ajuste_m}
            if dist_origem and dist_destino:
                pares = await conn.fetch("SELECT start_vid, end_vid, agg_cost FROM pgr_dijkstraCost($1::text, $2::bigint[], $3::bigint[], true) WHERE start_vid <> end_vid;", arestas_sql, list(dist_origem), list(dist_destino))
                if pares:
                    melhor = min(pares, key=lambda p: (round(dist_origem[int(p["start_vid"])] + dist_destino[int(p["end_vid"])], 1), float(p["agg_cost"])))
                    rows = await conn.fetch(pgr_query, int(melhor["start_vid"]), int(melhor["end_vid"]), arestas_sql)
        if not rows:
            return None

        total_length = 0.0
        trecho_ids = []
        features = []

        for row in rows:
            l = float(row["length"] or 0.0)
            total_length += l
            trecho_ids.append(int(row["id_trecho"]))
            if row["geojson"]:
                features.append({
                    "type": "Feature",
                    "geometry": json.loads(row["geojson"]),
                    "properties": {
                        "id_trecho": row["id_trecho"],
                        "name": row["name"],
                        "length": l,
                        "ivi_score":float(row["ivi_score"] or 0),
                        "sentido_cadastrado": row["sentido"],
                        "limites_importados": json.loads(row["limites_malha"]) if row["limites_malha"] else {},
                        "fonte_malha": row["fonte_malha"],
                        "verificado_em":row["limites_verificado_em"],
                        "valido_ate":row["limites_valido_ate"],
                        "status_limite":"CONFERENCIA_NECESSARIA"
                    }
                })

        velocidades_base_kmh = {
            "motorway": 90.0,
            "motorway_link": 50.0,
            "trunk": 80.0,
            "trunk_link": 45.0,
            "primary": 60.0,
            "primary_link": 40.0,
            "secondary": 50.0,
            "secondary_link": 35.0,
            "tertiary": 40.0,
            "tertiary_link": 30.0,
            "residential": 30.0,
            "living_street": 20.0,
            "unclassified": 30.0
        }
        fatores_declividade = {
            1.0: 1.00,
            2.0: 0.90,
            3.0: 0.75,
            4.0: 0.60
        }
        tempo_total_min = 0.0
        for row in rows:
            extensao_km = (float(row["length"] or 0.0)) / 1000.0
            tipo_via = str(row["highway"] or "residential").lower()
            v_base = velocidades_base_kmh.get(tipo_via, 30.0)
            dec = float(row["classe_declividade"]) if row["classe_declividade"] is not None else 1.0
            f_dec = fatores_declividade.get(dec, 1.00)
            if rain_mm > 0.0:
                f_chuva = max(0.70, 1.0 - (min(rain_mm, 100.0) / 100.0) * 0.25)
            else:
                f_chuva = 1.0
            v_real = max(10.0, v_base * f_dec * f_chuva)
            tempo_total_min += (extensao_km / v_real) * 60.0
        dist_km = round(total_length / 1000.0, 2)
        tempo_min = round(tempo_total_min, 1)

        result = {
            "distancia_km": dist_km,
            "tempo_min": tempo_min,
            "ids_trechos": trecho_ids,
            "trechos_excluidos_por_limites": blocked_edge_ids,
            "infraestrutura": resumir_rota(pontos, trecho_ids, vehicle_dimensions),
            "geojson": {
                "type": "FeatureCollection",
                "features": features
            }
        }
        result["infraestrutura"]["limites_mapa"]={"type":"FeatureCollection", "features":[f for f in features if f["properties"]["limites_importados"]]}

        cls._set_cache(cache_key, result)
        return result

    @classmethod
    def clear_cache(cls, tenant_id: Optional[str] = None):
        if tenant_id is None:
            cls._cache.clear()
        else:
            chaves = [k for k in cls._cache if k.startswith(f"{tenant_id}:")]
            for k in chaves:
                cls._cache.pop(k, None)

    @classmethod
    def cache_stats(cls, tenant_id: Optional[str] = None) -> Dict[str, Any]:
        if tenant_id is None:
            total = len(cls._cache)
        else:
            total = sum(1 for k in cls._cache if k.startswith(f"{tenant_id}:"))
        return {
            "total_entradas": total,
            "max_capacidade": cls._max_cache_size,
            "ttl_segundos": cls._cache_ttl_seconds
        }


