@tool
class_name FacetKtx2SrgbPostImport
extends EditorScenePostImportPlugin
## Narrowly-scoped Godot 4.x KTX2 sRGB post-import / runtime compensation helper (EXPERIMENTAL).
##
## Upstream context (Godot 4.7.stable, modules/ktx/texture_loader_ktx.cpp):
## - Linear UASTC KTX2 maps (KHR_DF_TRANSFER_LINEAR = 1: normal, ORM) transcode directly to
##   GPU-native BC7 (Image.FORMAT_BPTC_RGBA = 22, 8 bpp).
## - Color UASTC KTX2 maps (KHR_DF_TRANSFER_SRGB = 2: baseColor, emissive) fall back in
##   stock Godot 4.7 modules/ktx to uncompressed 32-bpp Image.FORMAT_RGBA8 (5) AND run CPU
##   Image::srgb_to_linear() into 8-bit uint8 channels, after which BaseMaterial3D
##   (source_color) applies hardware sRGB -> linear a second time (dark double-decode).
##
## Known boundary of this 8-bit post-import compensation:
## - Calling clear_mipmaps() -> linear_to_srgb() -> generate_mipmaps() restores single-sRGB
##   midtones and highlights within <= 1..2 / 255, and regenerates sRGB mip levels 1..N so
##   distant views do not stay dark.
## - Because modules/ktx already quantized linear light into 8-bit RGBA8 before GDScript
##   receives the Image, deep shadow sRGB levels (0..15) that collapsed into 8-bit linear
##   buckets 0..1 inside modules/ktx cannot be un-quantized here. Use *_master.glb (PNG)
##   in Godot 4.7 whenever lossless 8-bit dark shadow gradation is required, until upstream
##   modules/ktx transcodes sRGB UASTC directly to sRGB BC7 (BPTC) without CPU RGBA8
##   pre-linearization.

func _post_process(scene: Node) -> void:
	if scene != null:
		apply_ktx2_srgb_compensation(scene, false)


static func apply_ktx2_srgb_compensation(scene_root: Node, compress_bptc: bool = false) -> Dictionary:
	var compensated_textures := 0
	var bptc_linear_bindings := 0
	var seen := {}
	for ch in scene_root.find_children("*", "MeshInstance3D", true, false):
		var mi := ch as MeshInstance3D
		if mi.mesh == null:
			continue
		for si in range(mi.mesh.get_surface_count()):
			var mat := mi.mesh.surface_get_material(si)
			if not (mat is BaseMaterial3D):
				continue
			var bmat := mat as BaseMaterial3D
			for prop in ["albedo_texture", "emission_texture"]:
				var tex: Texture2D = bmat.get(prop)
				if tex == null or not (tex is ImageTexture):
					continue
				if seen.has(tex):
					bmat.set(prop, seen[tex])
					continue
				var im := tex.get_image()
				if im != null and not im.is_compressed() and im.get_format() == Image.FORMAT_RGBA8:
					var fixed_im := im.duplicate()
					fixed_im.clear_mipmaps()
					fixed_im.linear_to_srgb()
					fixed_im.generate_mipmaps()
					if compress_bptc:
						fixed_im.compress(Image.COMPRESS_BPTC)
					var new_tex := ImageTexture.create_from_image(fixed_im)
					seen[tex] = new_tex
					bmat.set(prop, new_tex)
					compensated_textures += 1
			for lprop in ["metallic_texture", "normal_texture", "ao_texture"]:
				var ltex: Texture2D = bmat.get(lprop)
				if ltex != null and ltex is ImageTexture:
					var lim := ltex.get_image()
					if lim != null and lim.get_format() == Image.FORMAT_BPTC_RGBA:
						bptc_linear_bindings += 1
	return {
		"compensated_srgb_textures": compensated_textures,
		"native_bptc_linear_bindings": bptc_linear_bindings,
	}
