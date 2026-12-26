@tool
class_name FacetGltfPbr2027Extension
extends GLTFDocumentExtension
## Packaged Godot 4.7+ GLTFDocumentExtension & runtime post-import hook for Facet 2027 glTF 2.0 materials.
##
## Scope & honesty boundary (measured on Godot 4.7-stable official 5b4e0cb0fd27):
## - Stock unmodified Godot 4.7 `GLTFDocument` ignores `KHR_materials_anisotropy`,
##   `KHR_materials_clearcoat`, `KHR_materials_sheen`, `KHR_materials_iridescence`,
##   `KHR_materials_diffuse_transmission`, `KHR_materials_ior`, `KHR_materials_specular`,
##   and `material.extras.facet_sss` (`anisotropy_enabled == false`, `clearcoat_enabled == false`,
##   `backlight_enabled == false`, `subsurf_scatter_enabled == false`), while preserving
##   `GLTFState.json["materials"]`, `GLTFState.get_images()`, and `mat.get_meta("extras")`.
## - Registering `FacetGltfPbr2027Extension` on `GLTFDocument` (or calling
##   `apply_facet_2027_from_state(root, state)`) deterministically wires those extensions onto
##   Godot `BaseMaterial3D` (`StandardMaterial3D`) or an optional Charlie+Airy `ShaderMaterial`.
## - Renders produced with this extension registered MUST be labeled as the documented Godot
##   post-import extension path, never as stock out-of-the-box Godot import behavior.

@export var promote_sheen_iridescence_shader: bool = false
@export var compensate_ktx2_srgb: bool = false
static var default_compensate_ktx2_srgb: bool = false
var last_import_receipt: Dictionary = {}
static var last_global_import_receipt: Dictionary = {}


func _import_post(state: GLTFState, root: Node) -> Error:
	if state == null or root == null:
		return OK
	var do_ktx2_comp := compensate_ktx2_srgb or default_compensate_ktx2_srgb
	last_import_receipt = apply_facet_2027_from_state(root, state, promote_sheen_iridescence_shader, do_ktx2_comp)
	last_global_import_receipt = last_import_receipt
	root.set_meta("facet_2027_import_receipt", last_import_receipt)
	return OK


static func _resolve_gltf_texture(gltf_json: Dictionary, gltf_images: Array, tex_info: Variant) -> Texture2D:
	if not (tex_info is Dictionary):
		return null
	var ti_dict := tex_info as Dictionary
	if not ti_dict.has("index"):
		return null
	var tex_idx := int(ti_dict["index"])
	var textures: Array = gltf_json.get("textures", [])
	if tex_idx < 0 or tex_idx >= textures.size():
		return null
	var tobj: Dictionary = textures[tex_idx]
	var img_idx := int(tobj.get("source", -1))
	if img_idx < 0 and tobj.has("extensions"):
		var tex_exts: Dictionary = tobj["extensions"]
		if tex_exts.has("KHR_texture_basisu"):
			img_idx = int((tex_exts["KHR_texture_basisu"] as Dictionary).get("source", -1))
		elif tex_exts.has("EXT_texture_webp"):
			img_idx = int((tex_exts["EXT_texture_webp"] as Dictionary).get("source", -1))
	if img_idx < 0 or img_idx >= gltf_images.size():
		return null
	var cand: Variant = gltf_images[img_idx]
	if cand is Texture2D:
		return cand as Texture2D
	return null


static func _inspect_anisotropy_mask_b(flow_tex: Texture2D) -> Dictionary:
	if flow_tex == null:
		return {"min_b": 1.0, "max_b": 1.0, "mean_b": 1.0, "is_partial_mask": false}
	var img := flow_tex.get_image()
	if img == null or img.is_empty():
		return {"min_b": 1.0, "max_b": 1.0, "mean_b": 1.0, "is_partial_mask": false}
	var probe := img.duplicate() as Image
	if probe.is_compressed():
		probe.decompress()
	probe.convert(Image.FORMAT_RGB8)
	var pw := mini(probe.get_width(), 64)
	var ph := mini(probe.get_height(), 64)
	if probe.get_width() != pw or probe.get_height() != ph:
		probe.resize(pw, ph, Image.INTERPOLATE_NEAREST)
	var sum_b := 0.0
	var min_b := 1.0
	var max_b := 0.0
	var zero_cnt := 0
	var high_cnt := 0
	var total := maxi(pw * ph, 1)
	for y in range(ph):
		for x in range(pw):
			var bv := probe.get_pixel(x, y).b
			sum_b += bv
			min_b = minf(min_b, bv)
			max_b = maxf(max_b, bv)
			if bv <= 0.10:
				zero_cnt += 1
			if bv >= 0.35:
				high_cnt += 1
	var is_partial := (zero_cnt >= 4) and (high_cnt >= 4)
	return {
		"min_b": min_b,
		"max_b": max_b,
		"mean_b": clampf(sum_b / float(total), 0.0, 1.0),
		"is_partial_mask": is_partial,
	}


static func _extract_alpha_to_rgb_texture(src_tex: Texture2D, col_tex: Texture2D = null) -> Texture2D:
	if src_tex == null:
		return null
	var img := src_tex.get_image()
	if img == null or img.is_empty():
		return src_tex
	var work := img.duplicate() as Image
	if work.is_compressed():
		work.decompress()
	work.convert(Image.FORMAT_RGBA8)
	var tw := mini(work.get_width(), 256)
	var th := mini(work.get_height(), 256)
	if work.get_width() != tw or work.get_height() != th:
		work.resize(tw, th, Image.INTERPOLATE_BILINEAR)
	var c_img: Image = null
	if col_tex != null and col_tex.get_image() != null and not col_tex.get_image().is_empty():
		c_img = col_tex.get_image().duplicate() as Image
		if c_img.is_compressed():
			c_img.decompress()
		c_img.convert(Image.FORMAT_RGBA8)
		if c_img.get_width() != tw or c_img.get_height() != th:
			c_img.resize(tw, th, Image.INTERPOLATE_BILINEAR)
	var out_img := Image.create(tw, th, false, Image.FORMAT_RGB8)
	for y in range(th):
		for x in range(tw):
			var a := work.get_pixel(x, y).a
			if c_img != null:
				var cp := c_img.get_pixel(x, y)
				out_img.set_pixel(x, y, Color(cp.r * a, cp.g * a, cp.b * a, 1.0))
			else:
				out_img.set_pixel(x, y, Color(a, a, a, 1.0))
	out_img.generate_mipmaps()
	return ImageTexture.create_from_image(out_img)


static func _apply_extensions_to_bmat(
	bmat: BaseMaterial3D,
	md: Dictionary,
	gltf_json: Dictionary,
	gltf_images: Array,
	counts: Dictionary
) -> bool:
	var exts: Dictionary = md.get("extensions", {})
	var extras: Dictionary = md.get("extras", {})
	if extras.is_empty() and bmat.has_meta("extras") and (bmat.get_meta("extras") is Dictionary):
		extras = bmat.get_meta("extras")

	var touched := false
	var is_masked_double_sided := String(md.get("alphaMode", "OPAQUE")) == "MASK" and bool(md.get("doubleSided", false))

	# 1. KHR_materials_anisotropy -> homogeneous StandardMaterial3D or flag heterogeneous B-mask for per-fragment ShaderMaterial
	if exts.has("KHR_materials_anisotropy"):
		var aniso: Dictionary = exts["KHR_materials_anisotropy"]
		var a_str := clampf(float(aniso.get("anisotropyStrength", 0.0)), 0.0, 1.0)
		if a_str > 0.0:
			var flow_tex := _resolve_gltf_texture(gltf_json, gltf_images, aniso.get("anisotropyTexture", null))
			var b_info := _inspect_anisotropy_mask_b(flow_tex)
			if bool(b_info["is_partial_mask"]):
				# Mark for per-fragment ShaderMaterial promotion on MeshInstance3D so B=0 texels receive exact 0.0 anisotropy
				bmat.set_meta("facet_partial_anisotropy_b_mask", true)
				bmat.anisotropy_enabled = false
			else:
				var eff_aniso := a_str
				if is_masked_double_sided:
					eff_aniso = minf(eff_aniso, 0.28)
				bmat.anisotropy_enabled = true
				bmat.anisotropy = eff_aniso
				if flow_tex != null:
					bmat.anisotropy_flowmap = flow_tex
			counts["anisotropy_activated"] = int(counts["anisotropy_activated"]) + 1
			touched = true

	# 2. KHR_materials_clearcoat -> StandardMaterial3D clearcoat
	if exts.has("KHR_materials_clearcoat"):
		var cc: Dictionary = exts["KHR_materials_clearcoat"]
		var cc_f := clampf(float(cc.get("clearcoatFactor", 0.0)), 0.0, 1.0)
		if cc_f > 0.0:
			bmat.clearcoat_enabled = true
			bmat.clearcoat = cc_f
			bmat.clearcoat_roughness = clampf(float(cc.get("clearcoatRoughnessFactor", 0.25)), 0.0, 1.0)
			var cc_tex := _resolve_gltf_texture(gltf_json, gltf_images, cc.get("clearcoatTexture", null))
			if cc_tex != null:
				bmat.clearcoat_texture = cc_tex
			counts["clearcoat_activated"] = int(counts["clearcoat_activated"]) + 1
			touched = true

	# 3. KHR_materials_transmission -> Godot transparent-cornea fallback with clearcoat highlight (non-refractive)
	if exts.has("KHR_materials_transmission"):
		var tr: Dictionary = exts["KHR_materials_transmission"]
		var tr_f := clampf(float(tr.get("transmissionFactor", 0.0)), 0.0, 1.0)
		if tr_f >= 0.25:
			bmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			var ac := bmat.albedo_color
			bmat.albedo_color = Color(ac.r, ac.g, ac.b, clampf(1.0 - tr_f * 0.96, 0.03, 1.0))
			bmat.clearcoat_enabled = true
			bmat.clearcoat = 1.0
			bmat.clearcoat_roughness = clampf(bmat.roughness, 0.005, 0.15)
			bmat.cull_mode = BaseMaterial3D.CULL_BACK
			counts["transparent_cornea_fallback_activated"] = int(counts.get("transparent_cornea_fallback_activated", 0)) + 1
			touched = true

	# 4. KHR_materials_ior & KHR_materials_specular -> dielectric Fresnel F0 / 0.08
	if exts.has("KHR_materials_ior") or exts.has("KHR_materials_specular"):
		var ior_val := 1.5
		if exts.has("KHR_materials_ior"):
			ior_val = maxf(1.0, float((exts["KHR_materials_ior"] as Dictionary).get("ior", 1.5)))
		var spec_f := 1.0
		if exts.has("KHR_materials_specular"):
			spec_f = clampf(float((exts["KHR_materials_specular"] as Dictionary).get("specularFactor", 1.0)), 0.0, 1.0)
		var r0 := (ior_val - 1.0) / (ior_val + 1.0)
		var f0 := r0 * r0 * spec_f
		bmat.metallic_specular = clampf(f0 / 0.08, 0.0, 1.0)
		counts["ior_specular_calibrated"] = int(counts["ior_specular_calibrated"]) + 1
		touched = true

	# 5. KHR_materials_diffuse_transmission -> StandardMaterial3D backlight (extracting Khronos Alpha to RGB)
	if exts.has("KHR_materials_diffuse_transmission"):
		var dt: Dictionary = exts["KHR_materials_diffuse_transmission"]
		var dt_f := clampf(float(dt.get("diffuseTransmissionFactor", 0.0)), 0.0, 1.0)
		if dt_f > 0.0:
			var dt_c: Array = dt.get("diffuseTransmissionColorFactor", [1.0, 1.0, 1.0])
			var dt_eff := dt_f * 0.18
			bmat.backlight_enabled = true
			bmat.backlight = Color(
				clampf(float(dt_c[0]) * dt_eff, 0.0, 1.0),
				clampf(float(dt_c[1]) * dt_eff, 0.0, 1.0),
				clampf(float(dt_c[2]) * dt_eff, 0.0, 1.0),
				1.0
			)
			var dt_tex := _resolve_gltf_texture(gltf_json, gltf_images, dt.get("diffuseTransmissionTexture", null))
			var dt_col_tex := _resolve_gltf_texture(gltf_json, gltf_images, dt.get("diffuseTransmissionColorTexture", null))
			if dt_tex != null:
				bmat.backlight_texture = _extract_alpha_to_rgb_texture(dt_tex, dt_col_tex)
			counts["diffuse_transmission_backlight_activated"] = int(counts["diffuse_transmission_backlight_activated"]) + 1
			touched = true

	# 6. material.extras.facet_sss (facet_sss_v1) -> empirically calibrated StandardMaterial3D skin subsurface strength
	if extras.has("facet_sss") and (extras["facet_sss"] is Dictionary):
		var sss: Dictionary = extras["facet_sss"]
		if String(sss.get("schema", "")) == "facet_sss_v1":
			var sss_w := clampf(float(sss.get("subsurface_weight", 0.35)), 0.0, 1.0)
			var scale_m := clampf(float(sss.get("subsurface_scale_m", 0.001)), 0.0002, 0.02)
			if sss_w > 0.0:
				bmat.subsurf_scatter_enabled = true
				bmat.subsurf_scatter_skin_mode = true
				bmat.subsurf_scatter_strength = clampf(sss_w * scale_m * 18.0, 0.004, 0.035)
				counts["facet_sss_skin_activated"] = int(counts["facet_sss_skin_activated"]) + 1
				touched = true

	# 7. KHR_materials_sheen & KHR_materials_iridescence -> domain-masked StandardMaterial3D rim lobe
	var has_sheen := exts.has("KHR_materials_sheen")
	var has_irid := exts.has("KHR_materials_iridescence")
	if (has_sheen or has_irid) and not is_masked_double_sided:
		bmat.rim_enabled = true
		var rim_amt := 0.22
		var rim_t := 0.72
		if has_sheen:
			var sh: Dictionary = exts["KHR_materials_sheen"]
			var scf: Array = sh.get("sheenColorFactor", [0.35, 0.35, 0.35])
			var peak_c := maxf(float(scf[0]), maxf(float(scf[1]), float(scf[2])))
			rim_amt = clampf(peak_c * 0.42, 0.08, 0.42)
			var sh_tex := _resolve_gltf_texture(gltf_json, gltf_images, sh.get("sheenColorTexture", null))
			if sh_tex != null:
				bmat.rim_texture = sh_tex
			counts["sheen_rim_or_shader_activated"] = int(counts["sheen_rim_or_shader_activated"]) + 1
		if has_irid:
			var ir: Dictionary = exts["KHR_materials_iridescence"]
			rim_amt = maxf(rim_amt, clampf(float(ir.get("iridescenceFactor", 0.5)) * 0.52, 0.12, 0.48))
			rim_t = 0.85
			var ir_tex := _resolve_gltf_texture(gltf_json, gltf_images, ir.get("iridescenceTexture", null))
			if ir_tex != null and bmat.rim_texture == null:
				bmat.rim_texture = ir_tex
			counts["iridescence_activated"] = int(counts["iridescence_activated"]) + 1
		bmat.rim = rim_amt
		bmat.rim_tint = rim_t
		touched = true

	if touched:
		counts["materials_touched"] = int(counts["materials_touched"]) + 1
	return touched


static func _collect_ktx2_srgb_image_indices(gltf_json: Dictionary) -> Dictionary:
	var textures: Array = gltf_json.get("textures", [])
	var images: Array = gltf_json.get("images", [])
	var srgb_imgs := {}
	var linear_imgs := {}

	var resolve_idx := func(tex_info: Variant) -> Array:
		if not (tex_info is Dictionary):
			return [-1, false]
		var td := tex_info as Dictionary
		if not td.has("index"):
			return [-1, false]
		var ti := int(td["index"])
		if ti < 0 or ti >= textures.size():
			return [-1, false]
		var tobj: Dictionary = textures[ti]
		var is_ktx := false
		var ii := int(tobj.get("source", -1))
		if tobj.has("extensions") and (tobj["extensions"] is Dictionary):
			var tex_exts: Dictionary = tobj["extensions"]
			if tex_exts.has("KHR_texture_basisu"):
				ii = int((tex_exts["KHR_texture_basisu"] as Dictionary).get("source", ii))
				is_ktx = true
		if ii >= 0 and ii < images.size():
			var im_d: Dictionary = images[ii]
			if String(im_d.get("mimeType", "")) == "image/ktx2":
				is_ktx = true
		return [ii, is_ktx]

	for m_item in gltf_json.get("materials", []):
		if not (m_item is Dictionary):
			continue
		var md := m_item as Dictionary
		var pbr: Dictionary = md.get("pbrMetallicRoughness", {})
		var exts: Dictionary = md.get("extensions", {})

		for srgb_ti in [
			pbr.get("baseColorTexture", null),
			md.get("emissiveTexture", null),
			(exts.get("KHR_materials_sheen", {}) as Dictionary).get("sheenColorTexture", null),
			(exts.get("KHR_materials_specular", {}) as Dictionary).get("specularColorTexture", null),
			(exts.get("KHR_materials_diffuse_transmission", {}) as Dictionary).get("diffuseTransmissionColorTexture", null),
		]:
			var r_s: Array = resolve_idx.call(srgb_ti)
			if int(r_s[0]) >= 0 and bool(r_s[1]):
				srgb_imgs[int(r_s[0])] = true

		for lin_ti in [
			pbr.get("metallicRoughnessTexture", null),
			md.get("normalTexture", null),
			md.get("occlusionTexture", null),
			(exts.get("KHR_materials_sheen", {}) as Dictionary).get("sheenRoughnessTexture", null),
			(exts.get("KHR_materials_specular", {}) as Dictionary).get("specularTexture", null),
			(exts.get("KHR_materials_clearcoat", {}) as Dictionary).get("clearcoatTexture", null),
			(exts.get("KHR_materials_clearcoat", {}) as Dictionary).get("clearcoatRoughnessTexture", null),
			(exts.get("KHR_materials_clearcoat", {}) as Dictionary).get("clearcoatNormalTexture", null),
			(exts.get("KHR_materials_anisotropy", {}) as Dictionary).get("anisotropyTexture", null),
			(exts.get("KHR_materials_transmission", {}) as Dictionary).get("transmissionTexture", null),
			(exts.get("KHR_materials_volume", {}) as Dictionary).get("thicknessTexture", null),
			(exts.get("KHR_materials_diffuse_transmission", {}) as Dictionary).get("diffuseTransmissionTexture", null),
			(exts.get("KHR_materials_iridescence", {}) as Dictionary).get("iridescenceTexture", null),
			(exts.get("KHR_materials_iridescence", {}) as Dictionary).get("iridescenceThicknessTexture", null),
		]:
			var r_l: Array = resolve_idx.call(lin_ti)
			if int(r_l[0]) >= 0:
				linear_imgs[int(r_l[0])] = true

	var pure_srgb := {}
	for k_idx in srgb_imgs.keys():
		if not linear_imgs.has(k_idx):
			pure_srgb[k_idx] = true
	return pure_srgb


static func _compensate_prelinearized_ktx2_srgb_images(gltf_json: Dictionary, gltf_images: Array) -> Dictionary:
	var srgb_ktx_indices := _collect_ktx2_srgb_image_indices(gltf_json)
	var by_img_idx := {}
	var by_orig_id := {}
	for k_idx in srgb_ktx_indices.keys():
		var ii := int(k_idx)
		if ii < 0 or ii >= gltf_images.size():
			continue
		var cand: Variant = gltf_images[ii]
		if not (cand is Texture2D):
			continue
		var orig_tex := cand as Texture2D
		var im := orig_tex.get_image()
		if im == null or im.is_empty() or im.is_compressed():
			continue
		var fmt := im.get_format()
		if fmt != Image.FORMAT_RGB8 and fmt != Image.FORMAT_RGBA8:
			continue
		var work := im.duplicate() as Image
		work.linear_to_srgb()
		work.generate_mipmaps()
		var comp_tex := ImageTexture.create_from_image(work)
		by_img_idx[ii] = comp_tex
		by_orig_id[orig_tex.get_instance_id()] = comp_tex
		gltf_images[ii] = comp_tex
	return {"by_img_idx": by_img_idx, "by_orig_id": by_orig_id}


static func apply_facet_2027_from_state(
	scene_root: Node,
	state: GLTFState,
	use_custom_sheen_iridescence_shader: bool = false,
	compensate_ktx2_srgb_opt: bool = false
) -> Dictionary:
	var gltf_json: Dictionary = state.json if state != null else {}
	var gltf_images: Array = []
	if state != null:
		for im_item in state.get_images():
			gltf_images.append(im_item)
	var state_mats: Array = []
	if state != null:
		for m_item in state.get_materials():
			state_mats.append(m_item)
	var res := apply_facet_2027_materials(
		scene_root,
		gltf_json,
		gltf_images,
		use_custom_sheen_iridescence_shader,
		state_mats,
		compensate_ktx2_srgb_opt
	)
	if state != null and state_mats.size() > 0:
		var typed_mats: Array[Material] = []
		typed_mats.assign(state_mats)
		state.set_materials(typed_mats)
	return res


static func apply_facet_2027_materials(
	scene_root: Node,
	gltf_json: Dictionary,
	gltf_images: Array,
	use_custom_sheen_iridescence_shader: bool = false,
	state_materials: Array = [],
	compensate_ktx2_srgb_opt: bool = false
) -> Dictionary:
	var ktx2_comp_by_img := {}
	var ktx2_comp_by_orig_id := {}
	if compensate_ktx2_srgb_opt:
		var comp_maps := _compensate_prelinearized_ktx2_srgb_images(gltf_json, gltf_images)
		ktx2_comp_by_img = comp_maps["by_img_idx"]
		ktx2_comp_by_orig_id = comp_maps["by_orig_id"]

	var mats_json: Array = gltf_json.get("materials", [])
	var meshes_json: Array = gltf_json.get("meshes", [])
	var mat_by_name := {}
	for mi in range(mats_json.size()):
		var md: Dictionary = mats_json[mi]
		var mname := String(md.get("name", ""))
		if mname != "" and not mat_by_name.has(mname):
			mat_by_name[mname] = md

	var counts := {
		"materials_touched": 0,
		"anisotropy_activated": 0,
		"per_fragment_anisotropy_shaders_promoted": 0,
		"clearcoat_activated": 0,
		"transparent_cornea_fallback_activated": 0,
		"diffuse_transmission_backlight_activated": 0,
		"facet_sss_skin_activated": 0,
		"ior_specular_calibrated": 0,
		"sheen_rim_or_shader_activated": 0,
		"iridescence_activated": 0,
		"shader_materials_promoted": 0,
		"ktx2_srgb_compensation_enabled": compensate_ktx2_srgb_opt,
		"ktx2_srgb_compensated_textures": ktx2_comp_by_img.size(),
	}
	var visited := {}
	var promoted_by_bmat := {}
	var md_by_bmat := {}

	# Direct 1:1 index pass over GLTFState.get_materials() (applies across both ImporterMesh and MeshInstance3D stages)
	var n_direct := mini(state_materials.size(), mats_json.size())
	for mi in range(n_direct):
		var m_res: Variant = state_materials[mi]
		if m_res != null and (m_res is BaseMaterial3D):
			var bmat_d := m_res as BaseMaterial3D
			var mk := bmat_d.get_instance_id()
			var md_d := mats_json[mi] as Dictionary
			md_by_bmat[mk] = md_d
			if not visited.has(mk):
				visited[mk] = true
				if compensate_ktx2_srgb_opt:
					var pbr_d0: Dictionary = md_d.get("pbrMetallicRoughness", {})
					var bc_comp0 := _resolve_gltf_texture(gltf_json, gltf_images, pbr_d0.get("baseColorTexture", null))
					if bc_comp0 != null and (bmat_d.albedo_texture == null or ktx2_comp_by_orig_id.has(bmat_d.albedo_texture.get_instance_id()) or ktx2_comp_by_img.size() > 0):
						if pbr_d0.has("baseColorTexture"):
							bmat_d.albedo_texture = bc_comp0
					var em_comp0 := _resolve_gltf_texture(gltf_json, gltf_images, md_d.get("emissiveTexture", null))
					if em_comp0 != null and md_d.has("emissiveTexture"):
						bmat_d.emission_texture = em_comp0
				_apply_extensions_to_bmat(bmat_d, md_d, gltf_json, gltf_images, counts)
			if bmat_d.has_meta("facet_partial_anisotropy_b_mask") and bool(bmat_d.get_meta("facet_partial_anisotropy_b_mask")):
				var smat_d := build_sheen_iridescence_shader_material(bmat_d, md_d.get("extensions", {}) as Dictionary, gltf_json, gltf_images)
				promoted_by_bmat[mk] = smat_d
				state_materials[mi] = smat_d
				counts["shader_materials_promoted"] = int(counts["shader_materials_promoted"]) + 1
				counts["per_fragment_anisotropy_shaders_promoted"] = int(counts["per_fragment_anisotropy_shaders_promoted"]) + 1

	var mesh_prim_mats := {}
	for m_idx in range(meshes_json.size()):
		var mobj: Dictionary = meshes_json[m_idx]
		var mn := String(mobj.get("name", ""))
		var prims: Array = mobj.get("primitives", [])
		var p_list: Array = []
		for pi in range(prims.size()):
			var pd: Dictionary = prims[pi]
			var mat_ref := int(pd.get("material", -1))
			if mat_ref >= 0 and mat_ref < mats_json.size():
				p_list.append(mats_json[mat_ref])
			else:
				p_list.append({})
		if mn != "":
			mesh_prim_mats[mn] = p_list

	var candidate_nodes: Array = []
	if scene_root != null:
		candidate_nodes.append(scene_root)
		for ch in scene_root.find_children("*", "", true, false):
			candidate_nodes.append(ch)

	for node_obj in candidate_nodes:
		if node_obj is MeshInstance3D:
			var mi_node := node_obj as MeshInstance3D
			if mi_node.mesh == null:
				continue
			var mesh_res := mi_node.mesh
			var surf_mats_hint: Array = mesh_prim_mats.get(mesh_res.resource_name, mesh_prim_mats.get(String(mi_node.name), []))
			for si in range(mesh_res.get_surface_count()):
				var mat := mesh_res.surface_get_material(si)
				if mat == null or not (mat is BaseMaterial3D):
					continue
				var bmat := mat as BaseMaterial3D
				var mat_key := bmat.get_instance_id()
				if promoted_by_bmat.has(mat_key):
					mesh_res.surface_set_material(si, promoted_by_bmat[mat_key] as ShaderMaterial)
					continue
				var md: Dictionary = {}
				if md_by_bmat.has(mat_key):
					md = md_by_bmat[mat_key]
				elif mat_by_name.has(bmat.resource_name):
					md = mat_by_name[bmat.resource_name]
				elif si < surf_mats_hint.size() and (surf_mats_hint[si] is Dictionary):
					md = surf_mats_hint[si]
				if md.is_empty():
					continue
				if not visited.has(mat_key):
					visited[mat_key] = true
					if compensate_ktx2_srgb_opt:
						var pbr_dm: Dictionary = md.get("pbrMetallicRoughness", {})
						if pbr_dm.has("baseColorTexture"):
							var bc_cm := _resolve_gltf_texture(gltf_json, gltf_images, pbr_dm.get("baseColorTexture", null))
							if bc_cm != null:
								bmat.albedo_texture = bc_cm
						if md.has("emissiveTexture"):
							var em_cm := _resolve_gltf_texture(gltf_json, gltf_images, md.get("emissiveTexture", null))
							if em_cm != null:
								bmat.emission_texture = em_cm
					_apply_extensions_to_bmat(bmat, md, gltf_json, gltf_images, counts)
				var exts: Dictionary = md.get("extensions", {})
				var needs_partial_aniso := bmat.has_meta("facet_partial_anisotropy_b_mask") and bool(bmat.get_meta("facet_partial_anisotropy_b_mask"))
				var wants_custom_sh := use_custom_sheen_iridescence_shader and (exts.has("KHR_materials_sheen") or exts.has("KHR_materials_iridescence"))
				if needs_partial_aniso or (wants_custom_sh and mi_node.skin == null and mesh_res.get_blend_shape_count() == 0):
					var smat := build_sheen_iridescence_shader_material(bmat, exts, gltf_json, gltf_images)
					promoted_by_bmat[mat_key] = smat
					mesh_res.surface_set_material(si, smat)
					counts["shader_materials_promoted"] = int(counts["shader_materials_promoted"]) + 1
					if needs_partial_aniso:
						counts["per_fragment_anisotropy_shaders_promoted"] = int(counts["per_fragment_anisotropy_shaders_promoted"]) + 1
		elif node_obj.get_class() == "ImporterMeshInstance3D":
			var im_mesh: Variant = node_obj.get("mesh")
			if im_mesh != null and im_mesh.has_method("get_surface_count"):
				var surf_hint_i: Array = mesh_prim_mats.get(String(im_mesh.resource_name), mesh_prim_mats.get(String(node_obj.name), []))
				for si in range(int(im_mesh.call("get_surface_count"))):
					var im_mat: Variant = im_mesh.call("get_surface_material", si)
					if im_mat != null and (im_mat is BaseMaterial3D):
						var bmat_i := im_mat as BaseMaterial3D
						var mk_i := bmat_i.get_instance_id()
						if promoted_by_bmat.has(mk_i) and im_mesh.has_method("set_surface_material"):
							im_mesh.call("set_surface_material", si, promoted_by_bmat[mk_i])
							continue
						var md_i: Dictionary = {}
						if mat_by_name.has(bmat_i.resource_name):
							md_i = mat_by_name[bmat_i.resource_name]
						elif si < surf_hint_i.size() and (surf_hint_i[si] is Dictionary):
							md_i = surf_hint_i[si]
						if not md_i.is_empty():
							if not visited.has(mk_i):
								visited[mk_i] = true
								if compensate_ktx2_srgb_opt:
									var pbr_di: Dictionary = md_i.get("pbrMetallicRoughness", {})
									if pbr_di.has("baseColorTexture"):
										var bc_ci := _resolve_gltf_texture(gltf_json, gltf_images, pbr_di.get("baseColorTexture", null))
										if bc_ci != null:
											bmat_i.albedo_texture = bc_ci
									if md_i.has("emissiveTexture"):
										var em_ci := _resolve_gltf_texture(gltf_json, gltf_images, md_i.get("emissiveTexture", null))
										if em_ci != null:
											bmat_i.emission_texture = em_ci
								_apply_extensions_to_bmat(bmat_i, md_i, gltf_json, gltf_images, counts)
							if bmat_i.has_meta("facet_partial_anisotropy_b_mask") and bool(bmat_i.get_meta("facet_partial_anisotropy_b_mask")) and im_mesh.has_method("set_surface_material"):
								var smat_i := build_sheen_iridescence_shader_material(bmat_i, md_i.get("extensions", {}) as Dictionary, gltf_json, gltf_images)
								promoted_by_bmat[mk_i] = smat_i
								im_mesh.call("set_surface_material", si, smat_i)
								counts["shader_materials_promoted"] = int(counts["shader_materials_promoted"]) + 1
								counts["per_fragment_anisotropy_shaders_promoted"] = int(counts["per_fragment_anisotropy_shaders_promoted"]) + 1

	return counts


static func build_sheen_iridescence_shader_material(
	base_mat: BaseMaterial3D,
	exts: Dictionary,
	gltf_json: Dictionary,
	gltf_images: Array
) -> ShaderMaterial:
	var cull_tok := "cull_disabled" if base_mat.cull_mode == BaseMaterial3D.CULL_DISABLED else "cull_back"
	var sh_code := "shader_type spatial;\nrender_mode blend_mix, depth_draw_opaque, " + cull_tok + ", diffuse_burley, specular_schlick_ggx;\n" + """

uniform vec4 albedo_color : source_color = vec4(1.0);
uniform bool has_albedo_tex = false;
uniform sampler2D tex_albedo : source_color, filter_linear_mipmap, repeat_enable;
uniform bool use_alpha_scissor = false;
uniform float alpha_scissor_threshold = 0.5;
uniform bool has_orm_tex = false;
uniform sampler2D tex_orm : hint_roughness_g, filter_linear_mipmap, repeat_enable;
uniform bool has_normal_tex = false;
uniform sampler2D tex_normal : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float metal_factor = 0.0;
uniform float rough_factor = 0.5;
uniform float spec_factor = 0.5;

uniform float aniso_strength = 0.0;
uniform bool use_aniso_tex = false;
uniform sampler2D tex_aniso : filter_linear_mipmap, repeat_enable;

uniform vec3 sheen_color = vec3(0.0);
uniform float sheen_roughness = 0.5;
uniform bool use_sheen_tex = false;
uniform sampler2D tex_sheen_col : source_color, filter_linear_mipmap, repeat_enable;
uniform sampler2D tex_sheen_rgh : filter_linear_mipmap, repeat_enable;

uniform float irid_factor = 0.0;
uniform float irid_ior = 1.56;
uniform float irid_min_nm = 160.0;
uniform float irid_max_nm = 420.0;
uniform bool use_irid_tex = false;
uniform sampler2D tex_irid : filter_linear_mipmap, repeat_enable;

void fragment() {
	vec4 bc = has_albedo_tex ? (texture(tex_albedo, UV) * albedo_color) : albedo_color;
	if (use_alpha_scissor) {
		ALPHA = bc.a;
		ALPHA_SCISSOR_THRESHOLD = alpha_scissor_threshold;
	}
	if (has_orm_tex) {
		vec3 orm = texture(tex_orm, UV).rgb;
		AO = orm.r;
		ROUGHNESS = clamp(orm.g * rough_factor, 0.04, 1.0);
		METALLIC = clamp(orm.b * metal_factor, 0.0, 1.0);
	} else {
		ROUGHNESS = clamp(rough_factor, 0.04, 1.0);
		METALLIC = clamp(metal_factor, 0.0, 1.0);
	}
	SPECULAR = spec_factor;
	if (has_normal_tex) {
		NORMAL_MAP = texture(tex_normal, UV).rgb;
	}

	if (use_aniso_tex && aniso_strength > 0.0) {
		vec3 af = texture(tex_aniso, UV).rgb;
		vec2 fxy = af.rg * 2.0 - 1.0;
		float flen = length(fxy);
		ANISOTROPY_FLOW = (flen > 1e-4) ? (fxy / flen) : vec2(1.0, 0.0);
		ANISOTROPY = clamp(aniso_strength * af.b, 0.0, 1.0);
	} else {
		ANISOTROPY = 0.0;
	}

	float ndotv = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float fres = pow(1.0 - ndotv, 3.0);

	vec3 sc = sheen_color;
	float sr = sheen_roughness;
	if (use_sheen_tex) {
		sc *= texture(tex_sheen_col, UV).rgb;
		sr *= texture(tex_sheen_rgh, UV).a;
	}
	vec3 sheen_lobe = sc * pow(1.0 - ndotv, mix(4.5, 1.6, clamp(sr, 0.05, 1.0))) * 0.45;

	vec3 irid_lobe = vec3(0.0);
	float ir_w = irid_factor;
	float ir_t = 0.5;
	if (use_irid_tex) {
		vec2 rg = texture(tex_irid, UV).rg;
		ir_w *= rg.r;
		ir_t = rg.g;
	}
	if (ir_w > 0.001) {
		float d_nm = mix(irid_min_nm, irid_max_nm, ir_t);
		float opd = 2.0 * irid_ior * d_nm * sqrt(max(1.0 - (1.0 - ndotv * ndotv) / (irid_ior * irid_ior), 0.05));
		vec3 phase = 6.2831853 * opd / vec3(650.0, 532.0, 460.0);
		vec3 airy = 0.5 + 0.5 * cos(phase);
		irid_lobe = airy * ir_w * fres * 0.38;
	}
	ALBEDO = clamp(bc.rgb + sheen_lobe + irid_lobe, vec3(0.0), vec3(1.0));
}
"""
	var shader := Shader.new()
	shader.code = sh_code
	var sm := ShaderMaterial.new()
	sm.resource_name = base_mat.resource_name + "_facet2027_shader"
	sm.shader = shader
	sm.set_meta("facet_2027_per_fragment_aniso", exts.has("KHR_materials_anisotropy"))
	sm.set_meta("facet_2027_per_fragment_rim", exts.has("KHR_materials_sheen") or exts.has("KHR_materials_iridescence"))
	sm.set_shader_parameter("albedo_color", base_mat.albedo_color)
	if base_mat.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR:
		sm.set_shader_parameter("use_alpha_scissor", true)
		sm.set_shader_parameter("alpha_scissor_threshold", base_mat.alpha_scissor_threshold)
	sm.set_shader_parameter("metal_factor", base_mat.metallic)
	sm.set_shader_parameter("rough_factor", base_mat.roughness)
	sm.set_shader_parameter("spec_factor", base_mat.metallic_specular)
	if base_mat.albedo_texture != null:
		sm.set_shader_parameter("has_albedo_tex", true)
		sm.set_shader_parameter("tex_albedo", base_mat.albedo_texture)
	if base_mat.roughness_texture != null:
		sm.set_shader_parameter("has_orm_tex", true)
		sm.set_shader_parameter("tex_orm", base_mat.roughness_texture)
	if base_mat.normal_texture != null:
		sm.set_shader_parameter("has_normal_tex", true)
		sm.set_shader_parameter("tex_normal", base_mat.normal_texture)

	if exts.has("KHR_materials_anisotropy"):
		var an: Dictionary = exts["KHR_materials_anisotropy"]
		sm.set_shader_parameter("aniso_strength", clampf(float(an.get("anisotropyStrength", 0.0)), 0.0, 1.0))
		var atex := _resolve_gltf_texture(gltf_json, gltf_images, an.get("anisotropyTexture", null))
		if atex != null:
			sm.set_shader_parameter("use_aniso_tex", true)
			sm.set_shader_parameter("tex_aniso", atex)

	if exts.has("KHR_materials_sheen"):
		var sh: Dictionary = exts["KHR_materials_sheen"]
		var scf: Array = sh.get("sheenColorFactor", [0.0, 0.0, 0.0])
		sm.set_shader_parameter("sheen_color", Vector3(float(scf[0]), float(scf[1]), float(scf[2])))
		sm.set_shader_parameter("sheen_roughness", float(sh.get("sheenRoughnessFactor", 0.5)))
		var st_col := _resolve_gltf_texture(gltf_json, gltf_images, sh.get("sheenColorTexture", null))
		var st_rgh := _resolve_gltf_texture(gltf_json, gltf_images, sh.get("sheenRoughnessTexture", null))
		if st_col != null and st_rgh != null:
			sm.set_shader_parameter("use_sheen_tex", true)
			sm.set_shader_parameter("tex_sheen_col", st_col)
			sm.set_shader_parameter("tex_sheen_rgh", st_rgh)

	if exts.has("KHR_materials_iridescence"):
		var ir: Dictionary = exts["KHR_materials_iridescence"]
		sm.set_shader_parameter("irid_factor", float(ir.get("iridescenceFactor", 0.0)))
		sm.set_shader_parameter("irid_ior", float(ir.get("iridescenceIor", 1.56)))
		sm.set_shader_parameter("irid_min_nm", float(ir.get("iridescenceThicknessMinimum", 160.0)))
		sm.set_shader_parameter("irid_max_nm", float(ir.get("iridescenceThicknessMaximum", 420.0)))
		var itex := _resolve_gltf_texture(gltf_json, gltf_images, ir.get("iridescenceTexture", null))
		if itex != null:
			sm.set_shader_parameter("use_irid_tex", true)
			sm.set_shader_parameter("tex_irid", itex)

	return sm
