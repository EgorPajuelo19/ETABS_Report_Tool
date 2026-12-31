"""
# image_utils.py
Utilidades seguras para manejo de imágenes en reportes Word/PDF y portada 3D:
- Resolución de rutas relativas y absolutas.
- Normalización Pillow -> RGB BytesIO (sin archivos temporales, corrige transparencia y EXIF).
- Preservación estricta de relación de aspecto dentro de bounding box (cm).
- Renderizado 3D del modelo estructural desde GeometryExtractor o placeholder arquitectónico.
- Captura de ventana activa de ETABS (Windows PrintWindow).
"""
from io import BytesIO
import os
from typing import Optional, Tuple

from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from PIL import Image, ImageOps

from utils.atomic_io import atomic_target
from utils.paths import ROOT_DIR
from utils.win_process import process_exe_name


def resolve_image_path(path: str, base_dir: str = ROOT_DIR) -> Optional[str]:
    """Resuelve rutas absolutas o relativas y verifica que el archivo exista."""
    if not path or not str(path).strip():
        return None
    norm = os.path.normpath(str(path).strip().strip('"'))
    if os.path.isabs(norm):
        return norm if os.path.isfile(norm) else None
    candidate = os.path.normpath(os.path.join(base_dir, norm))
    if os.path.isfile(candidate):
        return candidate
    if os.path.isfile(norm):
        return os.path.abspath(norm)
    return None


def _flatten_to_rgb(img: Image.Image, bg_rgb=(255, 255, 255)) -> Image.Image:
    """Corrige EXIF y compone canales alfa/paleta sobre un fondo sólido RGB."""
    img = ImageOps.exif_transpose(img)
    if img.mode == "P":
        if "transparency" in img.info:
            img = img.convert("RGBA")
        else:
            img = img.convert("RGB")
    if img.mode in ("RGBA", "LA"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (*bg_rgb, 255))
        composed = Image.alpha_composite(bg, rgba)
        return composed.convert("RGB")
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def normalize_image_for_docx(
    path: str,
    max_width_cm: float,
    max_height_cm: float,
    bg_rgb=(255, 255, 255),
    trim_whitespace: bool = False,
) -> Tuple[BytesIO, float, float]:
    """
    Normaliza una imagen en memoria (sin dejar archivos temporales en disco),
    compone transparencia sobre `bg_rgb` y calcula (width_cm, height_cm)
    respetando la relación de aspecto dentro del bounding box dado.
    """
    resolved = resolve_image_path(path)
    if not resolved:
        raise FileNotFoundError(f"Imagen no encontrada: {path}")

    with Image.open(resolved) as raw:
        rgb = _flatten_to_rgb(raw, bg_rgb=bg_rgb)

    if trim_whitespace:
        from PIL import ImageChops
        bg = Image.new("RGB", rgb.size, bg_rgb)
        diff = ImageChops.difference(rgb, bg)
        bbox = diff.getbbox()
        if bbox:
            pad = 6
            x0 = max(0, bbox[0] - pad)
            y0 = max(0, bbox[1] - pad)
            x1 = min(rgb.width, bbox[2] + pad)
            y1 = min(rgb.height, bbox[3] + pad)
            rgb = rgb.crop((x0, y0, x1, y1))

    w_px, h_px = rgb.size
    if w_px <= 0 or h_px <= 0:
        raise ValueError(f"Dimensiones inválidas en imagen: {resolved}")

    scale = min(max_width_cm / w_px, max_height_cm / h_px)
    width_cm = w_px * scale
    height_cm = h_px * scale

    buf = BytesIO()
    rgb.save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf, width_cm, height_cm


def render_3d_structure_from_geometry(
    geometry_extractor,
    output_path: str,
    title: str = "",
) -> Optional[str]:
    """
    Renderiza una vista isométrica 3D de la estructura a partir de GeometryExtractor
    (joints, frames y losas) usando Figure/FigureCanvasAgg sin pyplot global.
    """
    if geometry_extractor is None:
        return None
    try:
        joints = geometry_extractor.extract_joints()
        frames = geometry_extractor.extract_frames()
        areas = geometry_extractor.extract_areas()
    except Exception as e:
        print(f"[WARN] No se pudo leer geometría para vista 3D: {e}")
        return None

    if joints is None or joints.empty:
        return None

    joint_coords = {
        str(row["Joint"]): (float(row["X"]), float(row["Y"]), float(row["Z"]))
        for _, row in joints.iterrows()
    }
    if not joint_coords:
        return None

    fig = Figure(figsize=(6.4, 6.0), dpi=220)
    FigureCanvasAgg(fig)
    fig.patch.set_facecolor("white")
    ax = fig.add_subplot(111, projection="3d")
    ax.set_facecolor("white")

    # 1. Losas semitransparentes
    slab_faces = []
    if areas:
        for _aname, adata in areas.items():
            pts_3d = []
            for j in adata.get("joints", []):
                js = str(j)
                if js in joint_coords:
                    pts_3d.append(joint_coords[js])
            if len(pts_3d) >= 3:
                slab_faces.append(pts_3d)
    if slab_faces:
        poly_coll = Poly3DCollection(
            slab_faces,
            facecolors="#93c5fd",
            edgecolors="#3b82f6",
            linewidths=0.4,
            alpha=0.28,
        )
        ax.add_collection3d(poly_coll)

    # 2. Frames (columnas gruesas azul oscuro, vigas acero azulado)
    if frames is not None and not frames.empty:
        for _, row in frames.iterrows():
            ji = str(row.get("JointI", ""))
            jj = str(row.get("JointJ", ""))
            if ji not in joint_coords or jj not in joint_coords:
                continue
            p1, p2 = joint_coords[ji], joint_coords[jj]
            ftype = str(row.get("Type", "")).lower()
            dz = abs(p2[2] - p1[2])
            dx = abs(p2[0] - p1[0])
            dy = abs(p2[1] - p1[1])
            is_col = (ftype == "column") or (dz > max(dx, dy) * 0.6)
            if is_col:
                ax.plot(
                    [p1[0], p2[0]], [p1[1], p2[1]], [p1[2], p2[2]],
                    color="#1e3a5f", linewidth=2.6, solid_capstyle="round",
                )
            else:
                ax.plot(
                    [p1[0], p2[0]], [p1[1], p2[1]], [p1[2], p2[2]],
                    color="#2563eb", linewidth=1.4, solid_capstyle="round",
                )

    # Límites con aspecto proporcional
    xs = [p[0] for p in joint_coords.values()]
    ys = [p[1] for p in joint_coords.values()]
    zs = [p[2] for p in joint_coords.values()]
    cx, cy, cz = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs), 1.0)
    half = span * 0.56
    ax.set_xlim(cx - half, cx + half)
    ax.set_ylim(cy - half, cy + half)
    ax.set_zlim(min(zs) - span * 0.05, min(zs) + span * 1.05)

    ax.view_init(elev=21, azim=-48)
    ax.set_axis_off()
    try:
        ax.set_box_aspect((1, 1, 1))
    except Exception:
        pass

    if title:
        ax.set_title(title, fontsize=9, color="#475569", pad=0)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    fig.savefig(output_path, dpi=220, facecolor="white", bbox_inches="tight", pad_inches=0.02)
    fig.clf()

    # Recorte automático del margen blanco para que el edificio 3D llene el centro de la portada
    try:
        from PIL import ImageChops
        with Image.open(output_path) as im:
            rgb = im.convert("RGB")
            bg = Image.new("RGB", rgb.size, (255, 255, 255))
            diff = ImageChops.difference(rgb, bg)
            bbox = diff.getbbox()
            if bbox:
                pad = 16
                x0 = max(0, bbox[0] - pad)
                y0 = max(0, bbox[1] - pad)
                x1 = min(rgb.width, bbox[2] + pad)
                y1 = min(rgb.height, bbox[3] + pad)
                rgb.crop((x0, y0, x1, y1)).save(output_path, format="PNG")
    except Exception:
        pass
    return output_path


def render_structure_placeholder(output_path: str, project_name: str = "") -> str:
    """
    Genera un placeholder arquitectónico 3D extruido (wireframe isométrico limpio)
    cuando aún no se ha capturado ni cargado una imagen desde ETABS.
    """
    fig = Figure(figsize=(5.8, 5.4), dpi=200)
    FigureCanvasAgg(fig)
    fig.patch.set_facecolor("white")
    ax = fig.add_subplot(111, projection="3d")
    ax.set_facecolor("white")

    # Edificio esquemático 2x2 crujías x 4 pisos
    xs = [0.0, 4.5, 9.0]
    ys = [0.0, 4.0, 8.0]
    zs = [0.0, 3.0, 6.0, 9.0, 12.0]

    # Losas suaves
    slabs = []
    for z in zs[1:]:
        slabs.append([(xs[0], ys[0], z), (xs[-1], ys[0], z), (xs[-1], ys[-1], z), (xs[0], ys[-1], z)])
    ax.add_collection3d(
        Poly3DCollection(slabs, facecolors="#dbeafe", edgecolors="#60a5fa", linewidths=0.7, alpha=0.35)
    )

    # Columnas
    for x in xs:
        for y in ys:
            ax.plot([x, x], [y, y], [zs[0], zs[-1]], color="#1e3a5f", linewidth=2.2, alpha=0.65)

    # Vigas
    for z in zs[1:]:
        for y in ys:
            ax.plot([xs[0], xs[-1]], [y, y], [z, z], color="#3b82f6", linewidth=1.2, alpha=0.65)
        for x in xs:
            ax.plot([x, x], [ys[0], ys[-1]], [z, z], color="#3b82f6", linewidth=1.2, alpha=0.65)

    # Muro central en color acento sutil
    wall = [[(xs[1], ys[0], zs[0]), (xs[1], ys[1], zs[0]), (xs[1], ys[1], zs[-1]), (xs[1], ys[0], zs[-1])]]
    ax.add_collection3d(
        Poly3DCollection(wall, facecolors="#93c5fd", edgecolors="#1e40af", linewidths=0.7, alpha=0.35)
    )

    ax.set_xlim(-1.0, 10.0)
    ax.set_ylim(-1.0, 9.0)
    ax.set_zlim(0.0, 13.0)
    ax.view_init(elev=20, azim=-46)
    ax.set_axis_off()
    try:
        ax.set_box_aspect((1, 0.9, 1.2))
    except Exception:
        pass

    label = "Vista 3D Extruida del Modelo\n(Capture desde ETABS o cargue una imagen)"
    fig.text(0.5, 0.04, label, ha="center", va="bottom", fontsize=9, color="#64748b", style="italic")

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.10)
    fig.savefig(output_path, dpi=200, facecolor="white")
    fig.clf()
    return output_path


def _get_process_exe_name(pid: int) -> str:
    """Obtiene el nombre del ejecutable (basename) asociado a un PID en Windows."""
    return process_exe_name(pid)


def _find_viewport_rect(hwnd: int):
    """
    Rectángulo en pantalla de la vista gráfica más grande de ETABS ('3-D View', o en su
    defecto planta/elevación), sin menús ni árbol del modelo. None si no se identifica.
    """
    import win32gui

    found = []

    def _cb(child, _):
        try:
            if win32gui.IsWindowVisible(child):
                title = (win32gui.GetWindowText(child) or "").strip().lower()
                rank = next((r for r, t in enumerate(("3-d view", "plan view", "elevation view"))
                             if title.startswith(t)), None)
                x0, y0, x1, y1 = win32gui.GetWindowRect(child)
                if rank is not None and x1 - x0 > 200 and y1 - y0 > 150:
                    found.append((rank, -(x1 - x0) * (y1 - y0), (x0, y0, x1, y1)))
        except Exception:
            pass

    try:
        win32gui.EnumChildWindows(hwnd, _cb, None)
    except Exception:
        return None
    return min(found)[2] if found else None


def find_etabs_windows(
    exclude_pid: Optional[int] = None,
    exclude_hwnd: Optional[int] = None,
    model_name: str = "",
) -> list:
    """
    Lista exclusivamente ventanas top-level visibles cuyo proceso real sea `ETABS.exe`.
    Excluye siempre el proceso propio (`os.getpid()`), `exclude_pid`, `exclude_hwnd`
    y cualquier otra aplicación (IDEs, PyQt6, navegadores, explorador) cuyo título
    contenga la palabra 'ETABS'.
    """
    try:
        import win32gui
        import win32process
    except ImportError:
        return []

    own_pid = os.getpid()
    blocked_pids = {own_pid}
    if exclude_pid is not None:
        blocked_pids.add(int(exclude_pid))
    blocked_hwnd = int(exclude_hwnd) if exclude_hwnd is not None else None

    found = []

    def _enum_cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return
            if blocked_hwnd is not None and int(hwnd) == blocked_hwnd:
                return
            title = (win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return
            _tid, pid = win32process.GetWindowThreadProcessId(hwnd)
            if int(pid) in blocked_pids:
                return
            exe = _get_process_exe_name(pid)
            if exe.lower() != "etabs.exe":
                return
            minimized = bool(win32gui.IsIconic(hwnd))
            rect = win32gui.GetWindowRect(hwnd)
            w = max(0, rect[2] - rect[0])
            h = max(0, rect[3] - rect[1])
            if not minimized and (w <= 100 or h <= 100):
                return
            found.append({
                "hwnd": int(hwnd),
                "pid": int(pid),
                "exe": exe,
                "title": title,
                "rect": rect,
                "minimized": minimized,
                "area": w * h,
            })
        except Exception:
            return

    win32gui.EnumWindows(_enum_cb, None)
    # Priorizar el modelo conectado, luego ventanas NO minimizadas y de mayor área
    model = str(model_name or "").strip().lower()
    found.sort(key=lambda info: (
        0 if (model and model in info["title"].lower()) else 1,
        1 if info["minimized"] else 0,
        -info["area"],
    ))
    return found


def capture_etabs_viewport(
    output_path: str,
    exclude_hwnd: Optional[int] = None,
    model_name: str = "",
) -> Tuple[bool, str]:
    """
    Captura exclusivamente la ventana real del proceso `ETABS.exe` en Windows
    usando PrintWindow. Nunca captura la ventana propia de ETABS Report Tool
    ni otras aplicaciones que contengan 'ETABS' en su título.
    Retorna (True, output_path) o (False, mensaje_explicativo).
    """
    try:
        import ctypes
        import win32gui
        import win32ui
    except ImportError as e:
        return False, f"Librerías de captura Windows no disponibles: {e}"

    matches = find_etabs_windows(
        exclude_pid=os.getpid(), exclude_hwnd=exclude_hwnd, model_name=model_name
    )
    if not matches:
        return (
            False,
            "No se detectó una instancia abierta de ETABS (ETABS.exe). "
            "Abra su modelo en ETABS, o use 'Auto 3D' / 'Cargar Imagen'.",
        )

    non_minimized = [m for m in matches if not m["minimized"]]
    if not non_minimized:
        first_title = matches[0]["title"]
        return (
            False,
            f"ETABS ('{first_title}') está minimizado. "
            "Restaure la ventana de ETABS para capturar el modelo 3D, "
            "o use 'Auto 3D' / 'Cargar Imagen'.",
        )

    target = non_minimized[0]
    hwnd = target["hwnd"]
    left, top, right, bottom = target["rect"]
    width = right - left
    height = bottom - top
    if width <= 100 or height <= 100:
        return False, "La ventana de ETABS tiene dimensiones demasiado pequeñas para capturar."

    hwnd_dc = None
    mfc_dc = None
    save_dc = None
    save_bitmap = None
    try:
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        save_bitmap = win32ui.CreateBitmap()
        save_bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(save_bitmap)

        # PW_RENDERFULLCONTENT = 2 (captura OpenGL/DirectX/GPU en Win8+)
        result = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 2)
        if result != 1:
            result = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 0)
        if result != 1:
            return (
                False,
                "Windows no pudo capturar el contenido de la ventana de ETABS. "
                "Use 'Auto 3D' o 'Cargar Imagen'.",
            )

        bmpinfo = save_bitmap.GetInfo()
        bmpstr = save_bitmap.GetBitmapBits(True)
        img = Image.frombuffer(
            "RGB",
            (bmpinfo["bmWidth"], bmpinfo["bmHeight"]),
            bmpstr,
            "raw",
            "BGRX",
            0,
            1,
        )

        # Recortar a la vista gráfica; si no se identifica, quitar título, menús y barra de estado
        view = _find_viewport_rect(hwnd)
        if view is not None:
            box = (max(0, view[0] - left), max(0, view[1] - top),
                   min(width, view[2] - left), min(height, view[3] - top))
        else:
            crop_top = min(int(height * 0.14), 140)
            box = (0, crop_top, width, max(height - int(height * 0.04), crop_top + 100))
        img = img.crop(box)

        # Validar que la imagen no esté completamente negra/uniforme (ej. viewport GPU bloqueado)
        extrema = img.convert("L").getextrema()
        if extrema is not None and extrema[0] == extrema[1]:
            return (
                False,
                "La captura de ETABS resultó vacía o uniforme (el viewport gráfico no devolvió imagen). "
                "Asegúrese de que ETABS esté visible en pantalla o use 'Auto 3D' / 'Cargar Imagen'.",
            )

        with atomic_target(output_path) as tmp:
            img.save(tmp, format="PNG")
        return True, output_path
    except Exception as e:
        return False, f"Error capturando ventana ETABS: {e}"
    finally:
        if save_bitmap is not None:
            try:
                win32gui.DeleteObject(save_bitmap.GetHandle())
            except Exception:
                pass
        if save_dc is not None:
            try:
                save_dc.DeleteDC()
            except Exception:
                pass
        if mfc_dc is not None:
            try:
                mfc_dc.DeleteDC()
            except Exception:
                pass
        if hwnd_dc is not None:
            try:
                win32gui.ReleaseDC(hwnd, hwnd_dc)
            except Exception:
                pass
