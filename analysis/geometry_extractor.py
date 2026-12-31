"""
# geometry_extractor.py
Extrae geometria del modelo ETABS: joints, frames, areas y pisos.
Usa DatabaseTables (a traves de TableExtractor) y la API directa.

Columnas esperadas (ETABS v21+):
  - Joints: "Objects and Elements - Joints" -> ElmName, GlobalX, GlobalY, GlobalZ, Story
  - Frames: "Beam/Column Object Connectivity" -> UniquePtI, UniquePtJ, Story
  - Areas: "Floor Object Connectivity" -> UniquePt1..4, Story
  - Stories: "Story Definitions" -> Story, Height (acumulativo)
  - API: PointObj, FrameObj, AreaObj como fallback
"""
import pandas as pd
import numpy as np
from etabs.table_extractor import TableExtractor


# Factor de longitud a metros por eUnits de la API (1=lb_in ... 12=Ton_m ... 16=Ton_cm)
_LENGTH_TO_M = {
    1: 0.0254, 2: 0.3048, 3: 0.0254, 4: 0.3048,
    5: 0.001, 6: 1.0, 7: 0.001, 8: 1.0, 9: 0.001, 10: 1.0, 11: 0.001, 12: 1.0,
    13: 0.01, 14: 0.01, 15: 0.01, 16: 0.01,
}


class GeometryExtractor:
    """
    Extrae datos geometricos del modelo ETABS activo.
    Permite obtener la planta estructural filtrada por piso.
    """

    def __init__(self, sap_model):
        self.sap_model = sap_model
        self.extractor = TableExtractor(sap_model)
        # Caches
        self._joints_cache = None
        self._frames_cache = None
        self._areas_cache = None
        self._stories_cache = None

    def _to_m(self, max_value):
        """
        Factor para pasar longitudes de ETABS a metros según las unidades activas.
        Solo si la API no informa unidades se asume mm cuando el valor máximo supera 1000.
        """
        try:
            return _LENGTH_TO_M[int(self.sap_model.GetPresentUnits())]
        except Exception:
            return 0.001 if max_value > 1000 else 1.0

    # =================================================================
    #  JOINTS (Nodos / Puntos)
    # =================================================================
    def extract_joints(self):
        """
        Extrae coordenadas de todos los joints del modelo.
        Returns: DataFrame con columnas [Joint, X, Y, Z, Story]
        """
        if self._joints_cache is not None:
            return self._joints_cache

        print("[GEOM] Extrayendo coordenadas de joints...")

        # Metodo 1: "Point Object Connectivity" — tiene UniqueName, X, Y, Z, Story
        df = self.extractor.get_table("Point Object Connectivity")
        if not df.empty:
            print(f"   [OK] 'Point Object Connectivity' ({len(df)} filas)")
            result = self._normalize_joint_columns(df)
            if not result.empty:
                self._joints_cache = result
                print(f"   [OK] {len(result)} joints extraidos.")
                return result

        # Metodo 2: "Objects and Elements - Joints" — tiene ElmName, GlobalX, GlobalY, GlobalZ
        df = self.extractor.get_table("Objects and Elements - Joints")
        if not df.empty:
            print(f"   [OK] 'Objects and Elements - Joints' ({len(df)} filas)")
            result = self._normalize_joint_columns(df)
            if not result.empty:
                self._joints_cache = result
                print(f"   [OK] {len(result)} joints extraidos.")
                return result

        # Metodo 3: API directa
        print("   [WARN] Usando API directa para joints...")
        result = self._extract_joints_api()
        if not result.empty:
            self._joints_cache = result
            print(f"   [OK] {len(result)} joints extraidos via API.")
            return result

        print("   [ERROR] No se pudieron extraer joints.")
        return pd.DataFrame(columns=["Joint", "X", "Y", "Z", "Story"])

    def _extract_joints_api(self):
        """Fallback: extraer joints usando la API COM directa."""
        try:
            ret = self.sap_model.PointObj.GetNameList()
            if not ret or ret[0] == 0:
                return pd.DataFrame()

            names = list(ret[1])
            rows = []
            for name in names:
                coords = self.sap_model.PointObj.GetCoordCartesian(
                    name, 0.0, 0.0, 0.0
                )
                rows.append({
                    "Joint": str(name),
                    "X": float(coords[0]),
                    "Y": float(coords[1]),
                    "Z": float(coords[2]),
                    "Story": "",
                })
            df = pd.DataFrame(rows)
            df[["X", "Y", "Z"]] *= self._to_m(df[["X", "Y", "Z"]].abs().max().max())
            return df
        except Exception as e:
            print(f"   [ERROR] API PointObj fallo: {e}")
            return pd.DataFrame()

    def _normalize_joint_columns(self, df):
        """Normaliza nombres de columnas de joints a [Joint, X, Y, Z, Story]."""
        col_map = {}

        # Buscar columna de nombre del joint
        for cand in ["UniqueName", "ElmName", "Joint", "Name", "Label",
                      "Point", "ObjName"]:
            if cand in df.columns:
                col_map[cand] = "Joint"
                break

        # Buscar columnas de coordenadas (con variantes)
        for axis in ["X", "Y", "Z"]:
            for cand in [axis, f"Global{axis}", f"Global {axis}",
                         f"{axis} m", f"{axis} (m)", f"Coord{axis}"]:
                if cand in df.columns:
                    col_map[cand] = axis
                    break

        # Buscar columna Story
        for cand in ["Story", "StorySt"]:
            if cand in df.columns and cand not in col_map:
                col_map[cand] = "Story"
                break

        if "Joint" not in col_map.values():
            first_col = df.columns[0]
            col_map[first_col] = "Joint"

        df = df.rename(columns=col_map)

        # Verificar columnas requeridas
        for axis in ["X", "Y", "Z"]:
            if axis not in df.columns:
                print(f"   [WARN] Columna '{axis}' no encontrada. Disponibles: {list(df.columns)}")
                return pd.DataFrame(columns=["Joint", "X", "Y", "Z", "Story"])

        # Seleccionar y castear
        keep = ["Joint", "X", "Y", "Z"]
        if "Story" in df.columns:
            keep.append("Story")

        df = df[keep].copy()
        df["X"] = pd.to_numeric(df["X"], errors="coerce")
        df["Y"] = pd.to_numeric(df["Y"], errors="coerce")
        df["Z"] = pd.to_numeric(df["Z"], errors="coerce")
        df = df.dropna(subset=["X", "Y", "Z"]).reset_index(drop=True)
        df["Joint"] = df["Joint"].astype(str)

        if not df.empty:
            df[["X", "Y", "Z"]] *= self._to_m(df[["X", "Y", "Z"]].abs().max().max())

        if "Story" not in df.columns:
            df["Story"] = ""

        # Eliminar duplicados (ElmName puede repetirse)
        df = df.drop_duplicates(subset=["Joint"]).reset_index(drop=True)

        return df

    # =================================================================
    #  FRAMES (Vigas, Columnas)
    # =================================================================
    def extract_frames(self):
        """
        Extrae conectividad de frames (vigas/columnas).
        Returns: DataFrame con columnas [Frame, JointI, JointJ, Type, Story]
        """
        if self._frames_cache is not None:
            return self._frames_cache

        print("[GEOM] Extrayendo conectividad de frames...")

        all_frames = []

        # Metodo 1: Tablas separadas de Beams y Columns (mas confiable)
        for tname, ftype in [("Beam Object Connectivity", "Beam"),
                             ("Column Object Connectivity", "Column")]:
            df = self.extractor.get_table(tname)
            if not df.empty:
                print(f"   [OK] '{tname}' ({len(df)} filas)")
                normalized = self._normalize_connectivity(df, ftype)
                if not normalized.empty:
                    all_frames.append(normalized)

        if all_frames:
            result = pd.concat(all_frames, ignore_index=True)
            self._frames_cache = result
            print(f"   [OK] {len(result)} frames extraidos (tabla).")
            return result

        # Metodo 2: "Frame Assignments - Summary" 
        df = self.extractor.get_table("Frame Assignments - Summary")
        if not df.empty:
            print(f"   [OK] 'Frame Assignments - Summary' ({len(df)} filas)")
            # Esta tabla tiene UniqueName, Type, Story pero NO joints
            # Necesitamos la API para los joints
            result = self._extract_frames_from_summary(df)
            if not result.empty:
                self._frames_cache = result
                print(f"   [OK] {len(result)} frames extraidos (summary+API).")
                return result

        # Metodo 3: API directa
        print("   [WARN] Usando API directa para frames...")
        result = self._extract_frames_api()
        if not result.empty:
            self._frames_cache = result
            print(f"   [OK] {len(result)} frames extraidos via API.")
            return result

        print("   [ERROR] No se pudieron extraer frames.")
        return pd.DataFrame(columns=["Frame", "JointI", "JointJ", "Type", "Story"])

    def _normalize_connectivity(self, df, frame_type):
        """Normaliza tabla Beam/Column Object Connectivity."""
        col_map = {}

        for cand in ["UniqueName", "Name", "Label"]:
            if cand in df.columns:
                col_map[cand] = "Frame"
                break

        for cand in ["UniquePtI", "JointI", "PointI", "ElmJtI"]:
            if cand in df.columns:
                col_map[cand] = "JointI"
                break

        for cand in ["UniquePtJ", "JointJ", "PointJ", "ElmJtJ"]:
            if cand in df.columns:
                col_map[cand] = "JointJ"
                break

        for cand in ["Story", "StorySt"]:
            if cand in df.columns and cand not in col_map:
                col_map[cand] = "Story"
                break

        df = df.rename(columns=col_map)

        if "JointI" not in df.columns or "JointJ" not in df.columns:
            return pd.DataFrame()

        keep = [c for c in ["Frame", "JointI", "JointJ", "Story"] if c in df.columns]
        df = df[keep].copy()
        df["Type"] = frame_type

        for c in ["Frame", "JointI", "JointJ"]:
            if c in df.columns:
                df[c] = df[c].astype(str)

        return df

    def _extract_frames_from_summary(self, df_summary):
        """Extrae frames de Summary + API GetPoints para joints."""
        rows = []
        for _, row in df_summary.iterrows():
            uname = str(row.get("UniqueName", row.get("Label", "")))
            ftype = str(row.get("Type", ""))
            story = str(row.get("Story", ""))
            try:
                pts = self.sap_model.FrameObj.GetPoints(uname, "", "")
                rows.append({
                    "Frame": uname,
                    "JointI": str(pts[0]),
                    "JointJ": str(pts[1]),
                    "Type": ftype,
                    "Story": story,
                })
            except Exception:
                pass
        return pd.DataFrame(rows) if rows else pd.DataFrame()

    def _extract_frames_api(self):
        """Fallback: extraer frames con API directa."""
        try:
            ret = self.sap_model.FrameObj.GetNameList()
            if not ret or ret[0] == 0:
                return pd.DataFrame()

            names = list(ret[1])
            rows = []
            for name in names:
                try:
                    pts = self.sap_model.FrameObj.GetPoints(name, "", "")
                    rows.append({
                        "Frame": str(name),
                        "JointI": str(pts[0]),
                        "JointJ": str(pts[1]),
                        "Type": "",
                        "Story": "",
                    })
                except Exception:
                    pass
            return pd.DataFrame(rows)
        except Exception as e:
            print(f"   [ERROR] API FrameObj fallo: {e}")
            return pd.DataFrame()

    # =================================================================
    #  AREAS (Losas, Muros)
    # =================================================================
    def _get_area_points(self, area_name):
        """Get ALL vertices of an area object using API (includes opening notches)."""
        try:
            ret = self.sap_model.AreaObj.GetPoints(area_name)
            n_pts = ret[0] if ret else 0
            if n_pts >= 3 and ret[1]:
                return [str(p) for p in ret[1]]
        except Exception:
            pass
        return []

    def extract_areas(self):
        """
        Extrae objetos de area (losas) con sus vertices REALES.

        IMPORTANTE: Para losas con aberturas, AreaObj.GetPoints devuelve
        TODOS los vertices del poligono real (incluyendo la muesca de la
        abertura), no solo los 4 del borde exterior que da la tabla.
        """
        if self._areas_cache is not None:
            return self._areas_cache

        print("[GEOM] Extrayendo objetos de area...")

        areas = {}

        # "Floor Object Connectivity" para obtener story assignment + filtrar
        #   Solo usamos Order=1 para registrar la losa y su piso.
        df = self.extractor.get_table("Floor Object Connectivity")
        if not df.empty:
            print(f"   [OK] 'Floor Object Connectivity' ({len(df)} filas)")
            for _, row in df.iterrows():
                uname = str(row.get("UniqueName", ""))
                story = str(row.get("Story", ""))
                order_val = row.get("Order", 1)
                try:
                    order_num = int(order_val) if pd.notna(order_val) else 1
                except (ValueError, TypeError):
                    order_num = 1

                if order_num > 1 or story == "None" or not story.strip():
                    continue
                if uname in areas:
                    continue

                # Get outer boundary from table (4 points, no openings)
                boundary_joints = []
                for c in ["UniquePt1", "UniquePt2", "UniquePt3", "UniquePt4"]:
                    if c in row and pd.notna(row[c]) and str(row[c]).strip():
                        boundary_joints.append(str(row[c]))

                # Get REAL polygon joints from API (includes opening notches)
                real_joints = self._get_area_points(uname)
                if not real_joints:
                    real_joints = boundary_joints[:]

                if real_joints:
                    areas[uname] = {
                        "joints": real_joints,
                        "boundary_joints": boundary_joints,
                        "story": story,
                        "type": "Floor",
                    }

        # Complementar con "Area Assignments - Summary" para muros
        df_assign = self.extractor.get_table("Area Assignments - Summary")
        if not df_assign.empty:
            for _, row in df_assign.iterrows():
                uname = str(row.get("UniqueName", ""))
                if uname not in areas:
                    # Es un muro u otro tipo, no una losa
                    # Lo registramos pero no es critico para la planta
                    pass
                else:
                    prop_type = str(row.get("PropType", ""))
                    if prop_type:
                        areas[uname]["type"] = prop_type

        if areas:
            print(f"   [OK] {len(areas)} areas (losas) extraidas.")
        else:
            print("   [WARN] No se encontraron losas (Floor Object Connectivity vacia).")

        self._areas_cache = areas
        return areas

    # =================================================================
    #  STORIES (Pisos / Niveles)
    # =================================================================
    def extract_stories(self):
        """
        Extrae la lista de pisos con sus elevaciones.
        Returns: dict {StoryName: elevation_Z} ordenado de arriba hacia abajo.
        """
        if self._stories_cache is not None:
            return self._stories_cache

        print("[GEOM] Extrayendo definiciones de pisos...")
        stories = {}

        # Metodo 1: API directa (mas confiable, da elevaciones directamente)
        # NOTA: GetStories devuelve ret[0]=N pero las listas ret[1] y ret[2]
        # tienen N+1 entradas (Base + N stories). Usamos len(ret[1]).
        try:
            ret = self.sap_model.Story.GetStories()
            if ret and ret[1] is not None and len(ret[1]) > 0:
                elevs = [float(z) for z in ret[2]]
                k = self._to_m(max(abs(z) for z in elevs))
                # La entrada más baja es la base del modelo, no un piso.
                base_idx = elevs.index(min(elevs))
                stories = {
                    str(name): z * k
                    for i, (name, z) in enumerate(zip(ret[1], elevs)) if i != base_idx
                }
        except Exception as e:
            print(f"   [WARN] API Story.GetStories fallo: {e}")

        # Metodo 2: Tabla "Story Definitions" — tiene Height, no Elevation
        if not stories:
            df = self.extractor.get_table("Story Definitions")
            if not df.empty:
                col_name = None
                for c in ["Story", "Name", "Label"]:
                    if c in df.columns:
                        col_name = c
                        break
                col_height = None
                for c in ["Height", "Elevation", "Elev", "TopElev"]:
                    if c in df.columns:
                        col_height = c
                        break

                if col_name and col_height:
                    # Height es la altura de cada piso, necesitamos acumular
                    heights = []
                    for _, row in df.iterrows():
                        sname = str(row[col_name])
                        try:
                            heights.append((sname, float(row[col_height])))
                        except (ValueError, TypeError):
                            pass

                    # Acumular alturas de abajo hacia arriba
                    if heights:
                        # Invertir (ETABS da de arriba a abajo)
                        heights.reverse()
                        k = self._to_m(max(h for _, h in heights))
                        heights = [(n, h * k) for n, h in heights]
                        cumulative = 0
                        for sname, h in heights:
                            cumulative += h
                            stories[sname] = cumulative

        if stories:
            stories = dict(sorted(stories.items(),
                                  key=lambda x: x[1], reverse=True))
            print(f"   [OK] {len(stories)} pisos: {list(stories.keys())}")
        else:
            print("   [WARN] No se pudieron extraer pisos.")

        self._stories_cache = stories
        return stories

    # =================================================================
    #  GEOMETRIA POR PISO
    # =================================================================
    def get_floor_geometry(self, story_name, tolerance=0.15):
        """
        Retorna la geometria filtrada para un piso especifico.

        Parameters
        ----------
        story_name : str
            Nombre del piso (e.g., "Story1", "Story6").
        tolerance : float
            Tolerancia vertical (m) para asociar joints a un piso.

        Returns
        -------
        dict con:
            'joints': DataFrame [Joint, X, Y, Z] del piso
            'frames': DataFrame [Frame, JointI, JointJ, Type] -- solo horizontales
            'areas': dict {AreaName: {'joints': [...], coords: [(x,y), ...]}}
            'elevation': float -- elevacion Z del piso
        """
        joints = self.extract_joints()
        frames = self.extract_frames()
        areas = self.extract_areas()
        stories = self.extract_stories()

        if story_name not in stories:
            print(f"   [WARN] Piso '{story_name}' no encontrado. Disponibles: {list(stories.keys())}")
            return None

        z_piso = stories[story_name]
        print(f"[GEOM] Filtrando geometria para '{story_name}' (Z={z_piso:.2f} m)...")

        # 1. Filtrar joints de este piso
        #    Prioridad: usar columna Story si existe
        if "Story" in joints.columns and joints["Story"].notna().any():
            story_joints = joints[joints["Story"] == story_name]
            if story_joints.empty:
                # Fallback a filtro por Z
                story_joints = joints[
                    (joints["Z"] >= z_piso - tolerance) &
                    (joints["Z"] <= z_piso + tolerance)
                ]
        else:
            story_joints = joints[
                (joints["Z"] >= z_piso - tolerance) &
                (joints["Z"] <= z_piso + tolerance)
            ]

        floor_joints = story_joints.copy().reset_index(drop=True)
        joint_names_set = set(floor_joints["Joint"].values)

        # 2. Filtrar frames de este piso
        if "Story" in frames.columns and frames["Story"].notna().any():
            floor_frames = frames[frames["Story"] == story_name].copy()
        else:
            mask = (
                frames["JointI"].isin(joint_names_set) &
                frames["JointJ"].isin(joint_names_set)
            )
            floor_frames = frames[mask].copy()

        # Solo frames horizontales (vigas): filtrar por Type si disponible
        if "Type" in floor_frames.columns:
            beams = floor_frames[floor_frames["Type"].str.lower().isin(["beam", ""])]
            if not beams.empty:
                floor_frames = beams

        floor_frames = floor_frames.reset_index(drop=True)

        # 3. Filtrar areas de este piso y resolver coordenadas
        floor_areas = {}
        joint_coords = {
            row["Joint"]: (row["X"], row["Y"])
            for _, row in joints.iterrows()
        }

        for aname, adata in areas.items():
            # Filtrar por story name
            if adata.get("story", "") == story_name:
                area_joints = adata["joints"]
                coords = []
                for j in area_joints:
                    if j in joint_coords:
                        coords.append(joint_coords[j])

                # Also resolve outer boundary coords (4 pts, no openings)
                bnd_joints = adata.get("boundary_joints", area_joints)
                boundary_coords = []
                for j in bnd_joints:
                    if j in joint_coords:
                        boundary_coords.append(joint_coords[j])

                if len(coords) >= 3:
                    floor_areas[aname] = {
                        "joints": area_joints,
                        "coords": coords,
                        "boundary_coords": boundary_coords if len(boundary_coords) >= 3 else coords,
                    }

        print(f"   [OK] Piso '{story_name}': "
              f"{len(floor_joints)} joints, "
              f"{len(floor_frames)} frames, "
              f"{len(floor_areas)} areas")

        return {
            "joints": floor_joints,
            "frames": floor_frames,
            "areas": floor_areas,
            "elevation": z_piso,
            "story": story_name,
        }
