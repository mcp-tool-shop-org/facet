import type { SiteConfig } from '@mcptoolshop/site-theme';

const REPO = 'https://github.com/mcp-tool-shop-org/facet';
// (the record lives on GitHub; handbook pages link to it directly)

export interface LicenceRow {
  readonly component: string;
  readonly detail: string;
}

export const licenceComparison: {
  readonly included: readonly LicenceRow[];
  readonly excluded: readonly LicenceRow[];
} = {
  included: [
    { component: 'Pixal3D', detail: 'MIT' },
    { component: 'TRELLIS.2', detail: 'MIT' },
    { component: 'VAST-AI/UniRig', detail: 'MIT' },
    { component: 'Qwen-Image-2512 / 2511', detail: 'Apache-2.0' },
    { component: 'SDXL', detail: 'OpenRAIL++' },
    { component: 'MV-Adapter', detail: 'Open weights' },
    { component: 'open3d', detail: 'Apache-2.0' },
    { component: 'spandrel', detail: 'MIT' },
    { component: 'RealESRGAN 6B', detail: 'BSD-3' },
    { component: 'Blender, numpy, scipy, trimesh', detail: 'GPL / BSD / MIT' },
  ],
  excluded: [
    {
      component: 'nvdiffrast',
      detail: 'Non-commercial — enforced by a structural tripwire, not by attestation',
    },
    {
      component: 'Hunyuan3D-Paint',
      detail: 'Licence void in EU / UK / South Korea',
    },
    {
      component: 'MVPaint, TEXGen',
      detail: 'No licence at all',
    },
    {
      component: 'UltraSharp, SUPIR, StableSR',
      detail: 'Non-commercial upscalers',
    },
  ],
};

export const config: SiteConfig = {
  title: 'facet — styled 2D concept to textured 3D asset',
  description:
    'A local-first, licence-clean route from a form-exaggerated clay concept to a textured 3D asset, with the style applied on the asset in texture space rather than painted per view. Four accepted assets across four subject classes, at zero credits.',
  logoBadge: 'FA',
  brandName: 'facet',
  handbookUrl: 'handbook/',
  handbookLabel: 'Handbook',
  repoUrl: REPO,
  packageUrl: 'https://pypi.org/project/facet-mcp/',
  packageLabel: 'PyPI',
  footerText:
    'MIT Licensed — built by <a href="https://github.com/mcp-tool-shop-org" style="color:var(--color-muted);text-decoration:underline">mcp-tool-shop-org</a>. Every number on this page is measured and links to the ruling that established it.',

  hero: {
    badge: 'v0.14.0 · MIT · local-first · zero credits',
    headline: 'A styled 2D concept becomes a',
    headlineAccent: 'textured 3D asset.',
    description:
      'Style is applied <strong>on the asset</strong> in texture space — not painted per view and stitched. Runs local-first on your own GPU with a metered cloud step only where 31 GiB restylize graphs exceed local VRAM, and zero non-commercial dependencies anywhere in the chain.',
    primaryCta: { href: 'handbook/', label: 'Read the Handbook' },
    secondaryCta: { href: `${REPO}/tree/main/docs/experiments`, label: 'Read the record' },
    previews: [
      {
        label: 'Zero-Python MCP record index',
        code: 'npx -y @mcptoolshop/facet --self-check --json',
      },
      {
        label: 'Install all 8 3D measurement MCP tools',
        code: 'pip install "facet-mcp[measure-full]" && facet-measure --self-check',
      },
      {
        label: 'Preflight geometry, UVs & rig weights',
        code: 'python tools/charter_preflight.py --glb asset.glb --archetype hero_face_hands --require-uv --check-rig-deformation',
      },
    ],
  },

  sections: [
    {
      kind: 'data-table',
      id: 'assets',
      title: 'Four accepted assets, four subject classes',
      subtitle:
        'Each ruled by the Director at full zoom — never just a metric clearing a threshold. Reference / brush / dilation shares depend on subject geometry; read every row against its own pre-registered reach ceiling (86–93% achieved across all four).',
      columns: ['Subject', 'Class', 'Accepted', 'Ref / brush / dilation', 'Ruling'],
      rows: [
        ['Character (W3)', 'humanoid', '2026-08-04', '68.8 / 4.2 / 27.0', 'E08 Amendment 35'],
        ['Galleon', 'vehicle · thin rigging', '2026-08-05', '36.89 / 6.87 / 56.24', 'E04 Ruling 29'],
        ['Dragon', 'beast · wing membranes', '2026-08-07', '44.15 / 3.07 / 52.78', 'E12 Ruling 28'],
        ['Longsword', 'prop · near-2D, grey-on-grey', '2026-08-08', '45.25 / 2.07 / 52.68', 'E14 Ruling 32'],
      ],
    },
    {
      kind: 'data-table',
      id: 'charter-lanes',
      title: 'Charter Worlds 7-lane & Facet 2027 PBR toolkit (v0.14.0)',
      subtitle:
        'Seven local asset lanes plus license-clean character backends, 478-point facial rigging, biophysical PBR, and <25 MB KTX2 runtime packaging — verified on an RTX 5090 with zero nvdiffrast at $0.00 cloud spend.',
      columns: ['Lane', 'Archetype', 'Key tools', 'Measured v0.11.1–v0.14.0 result'],
      rows: [
        [
          'Architecture kit',
          'architecture_kit',
          'blender_norm_decimate.py, kit_prepare.py, _blender_lod.py',
          '517k verts (r_open=0.000103); exact 2.0 x 2.5 x 0.5 m snap; UV2 overlap 0.000042; LOD0/1/2 720k/324k/144k tris; dielectric granite PBR',
        ],
        [
          'Props & foliage',
          'environment_prop / foliage',
          'blender_norm_decimate.py, kit_prepare.py, mesh_clean.py',
          'Prop: 194k verts, 1.05 m, _COL hull, LOD0/1/2. Foliage: 901k verts, 4.5 m, _WIND_WEIGHT (0 COLOR_0), LOD0/1/2 drift 0.00504',
        ],
        [
          'Vehicle / ship',
          'vehicle_ship',
          'blender_norm_decimate.py, ship_rig.py, charter_preflight.py',
          '814k verts, 7.83 m hull, oak rudder/mast/stays, 23 deg lug sail (_CLOTH_PIN, 0 COLOR_0), 6/6 socket_*; C3 ship_gentle_roll',
        ],
        [
          'Multi-limb exotic',
          'multi_limb_exotic',
          'unirig_local.py, rig_anatomy.py, mesh_clean.py',
          '702k verts (n_stalks=0), 23j arachnid (8/8 leg chains), dielectric chitin PBR, BIN SHA-256 identical; C3 arachnid_skitter 0 NaN',
        ],
        [
          'Hero face & hands',
          'hero_face_hands',
          'unirig_local.py, hand_face_rig.py, hero_face_detail.py',
          '730k verts (n_stalks=0), 52j (30/30 phalanges, jaw + eye sockets, 6 morphs), 1024px hero_head_detail; C3 idle_breathe 0 NaN',
        ],
        [
          'Wearable & glass PBR',
          'wearable_modular / transparent_pbr',
          'pbr_material_pack.py, charter_preflight.py',
          'Lantern: 828k verts, KHR_materials_transmission glass over 95k brass burner verts. Barbute helmet: 697k verts, oiled-steel PBR, intrusion 0.0',
        ],
        [
          'PBR & lookdev sheets',
          'pbr_lookdev',
          'verify/lookdev_sheet.py, charter_preflight.py',
          '3x2 neutral-HDRI lookdev sheets + 1024x1024 --closeup-out 1:1 panels with *_COL hidden; 8/8 blind audit PASS (8.51/10 mean)',
        ],
        [
          'Character, 478-pt face & room slice',
          'hero_character / facet.room_spec.v1 (v0.12–v0.13)',
          'character_backends.py, face_landmarks_478.py, face_muscle_rig.py, room_compiler.py, verify_dual_collision.py',
          'Pixal3D + patched-CuMesh TRELLIS.2 (--rembg-policy); LiteRT 478-pt + 52-ch FaceMesh V2; 60 Hz JALI FACE_PMBANK_v1; two-room slice with <=0.5mm LOD border lock & Charter Worlds co-registration',
        ],
        [
          'Facet 2027 PBR & <25 MB KTX2',
          'pbr_2027_slices_1_to_5 / runtime_ktx2 (v0.14.0)',
          'intrinsic_svbrdf_fuse.py, segment_3d_materials.py, biophysical_skin_eyes.py, compile_fur_groom.py, runtime_lod_pack.py',
          'MikkTSpace + UASTC+Zstd KTX2 (E75); conductor-aware SVBRDF + 13-class 3D segmentation (E76); closed 2-layer IOR=1.376 eyes (E77); anisotropic fur + Godot 4.7 / UE 5.5 hooks (E78); <25 MB runtime KTX2 (-89.05% sparse morphs, E79)',
        ],
      ],
    },
    {
      kind: 'features',
      id: 'why',
      title: 'What makes it work',
      subtitle: 'Six findings that each cost an experiment, and each generalise.',
      features: [
        {
          title: 'Form first, style second',
          desc: 'Image-to-3D reconstructors read surface noise as geometry. A heavily stylized sprite fights the reconstructor; a clean sculpt-like clay with exaggerated planes comes back with better topology. The styled twin is generated alongside, and stays as the colour reference.',
        },
        {
          title: 'Twins belong to a mesh',
          desc: 'A styled twin carries the silhouette of the mesh it was rendered from. Reuse one across meshes and coverage collapses 62% → 22.7%, because the arms and sword project into empty space. Generate twins from the mesh you are about to texture — every time.',
        },
        {
          title: 'Identity belongs to the prompt',
          desc: 'Contradict the specification on eight named elements and the prompt wins 8 of 8 — median ΔE 46.3 against 6.2 on held controls. The mesh and control hold structure; named attributes ride the prompt. A canon element not named in the prompt arrived by accident and will leave the same way.',
        },
        {
          title: 'Ask geometry, not a threshold',
          desc: 'Corner-median keying has failed four times here — painted art has a gradient, clay is grey on grey, diffusion paints a lit backdrop, and a diffusion reference’s own corners span L* 48.1–81.1. Replacing the key with the exact raycast silhouette moved reference coverage 28.4% → 39.1% of valid texels, strictly additive, with no diffusion and no GPU.',
        },
        {
          title: 'Cull from the atlas, never the mesh',
          desc: '49% of atlas texels are never visible from outside. Excluding those faces from the UV layout cut interpolation 68%. Excluding rather than deleting makes the failure impossible instead of detectable — deletion needs a perfect gate forever, and the obvious gate scored 1.00000 on a mesh with a hole through the torso.',
        },
        {
          title: 'Gate the failure mode, not the success mode',
          desc: 'The recurring lesson. A gate written against what the operation looks like when it works will pass a broken artifact confidently. Ask what it looks like when it goes wrong, then check for that — and if the quantity you care about is measurable, gate on it rather than on a proxy for it.',
        },
      ],
    },
    {
      kind: 'features',
      id: 'method',
      title: 'How the repo is run',
      subtitle:
        'The discipline is the product as much as the pipeline is. It exists because an earlier arc ran ten sessions that each judged their own output and wrote conclusions the next session read as fact.',
      features: [
        {
          title: 'Spec before, report after, ruling last',
          desc: 'Every non-trivial change runs as a numbered experiment. The session that designs an experiment does not grade its results, and the session that runs it does not decide what they mean. Seventy-nine experiments are in the record, each with its predictions stated before the measurement.',
        },
        {
          title: 'Corrections in place, never deletions',
          desc: 'A claim that turns out wrong stays, annotated with the measurement that overturned it — because the correction is more useful than a tidy page. Six inherited claims were falsified in the founding session alone, and each one is still readable beside what replaced it.',
        },
        {
          title: 'Failures stay next to the code',
          desc: 'tools/superseded/ is not an archive. It is the mechanism that stops a falsified approach quietly becoming doctrine again — anyone can run those tools and watch them fail the same way, with the reason written down.',
        },
        {
          title: 'A negative result is a full success',
          desc: 'Arms that halt at their own pre-registered gates are reported and closed rather than tuned toward a number. One arm cut dilation source distance 70× and changed nothing to the eye — that measurement redirected four experiments’ worth of work.',
        },
        {
          title: 'The record is queryable',
          desc: 'A SQLite + FTS5 index over the whole trail, verified on four legs: byte-identical determinism across interpreters, counts against independent greps, zero dangling pointers, and a seeded question gate that grows with the record. It found a ruling count the prose had wrong at three sites, by counting the record itself.',
        },
        {
          title: 'Tests ride the commit',
          desc: '1639 tests collected across two tiers, with paths-gated CI on the 1582 hermetic ones. A commit that changes tool code carries tests for that code in the same commit; recorded anchors are ported into the harness rather than left in reports.',
        },
      ],
    },
    {
      kind: 'data-table',
      id: 'honest',
      title: 'What is not solved',
      subtitle:
        'Named, measured, located in code, and left on the front page. A page that only lists wins is not a status report.',
      columns: ['Defect', 'Measured', 'Where'],
      rows: [
        [
          'The blade band carries no stage-1 reference',
          '0.00% per view on all eight cameras; the union rescues 55.72%. Steel on a grey backdrop sits on the key’s own threshold.',
          'Global 0.06 cut on a low-contrast feature',
        ],
        [
          'Stroke seams are unlevelled by default',
          'Historical commits step 5.5× ordinary texture variation (9.5× on the forehead). Opt-in --seam-sigma cuts steps >75% in T105 while keeping styled texels at 0.000000 delta; unlevelled remains default for replay parity.',
          'texpass_iter.py — opt-in --seam-sigma awaiting live-subject ruling',
        ],
        [
          'Legacy default dilation bleeds across gutters',
          'Under legacy flood, 74.9% of 813,773 dilated texels source from another island (median 0.177 away). --island-bounded and --surface-aware close gutter bleed; legacy default kept for byte-replay.',
          'texpass_finalize.py — opt-in flags close gutter bleed',
        ],
        [
          'Reconstructions are hollow double-walled shells',
          'Walls ~two voxels around an empty cavity, measured three independent ways with two accepted assets as controls.',
          'Route-wide property — no volumetric predicate is valid',
        ],
        [
          'One subject will not cloud auto-rig',
          'Cloud rigger discriminator stays open. Locally, MIT UniRig rigged armored Drell (34j), A1 (28j), dragon (27j), arachnid (23j, n_stalks=0), and hero captain (52j); v0.11.1–v0.12.1 closed stalactites, UV micro-seams, and signed DC-wall skinning.',
          'canon/BASE-FIGURE.md — cloud open; local UniRig closed',
        ],
        [
          'Prop mounting awaiting live textured hero zoom ruling',
          'Calibrated 1,150 mm longsword (min=0.00000, 87.3 cm^2), 340 mm lantern (0.0004 mm), rigid_socket barbute helmet (intrusion 0.0), and glass lantern measured. Director zoom ruling on a textured posed hero remains the next bar.',
          'verify/prop_contact.py — geometry complete; zoom ruling pending',
        ],
      ],
    },
  ],
};
