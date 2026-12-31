---
title: A character in motion
description: Inspect a reconstructed character through fitting, rigging and a 192 px motion bake.
sidebar:
  order: 2
---

[Play The crossing](../../#crossing) · [Open the silent film at full size](../../crossing.mp4)

A long red coat makes the turn of the torso easy to see. It also makes a poor shoulder weight visible from across the room. In this shot, watch the sleeve where the arm passes the chest.

## What the reconstruction supplied

Facet reconstructed the body and clothing from one front reference. The surface needed more work around the face and hands. A fitted material supplied the face, which holds one expression. The digits came from replacement hand geometry, with 15 finger joints per hand. Separate cuffs cover the joins at the wrists.

Before the motion bake, the artist adjusted the weights across the welded underarm surface. That removed a flap of coat moving with the elbow. Compare the same raised-arm pose from the front and back to catch this type of defect.

## Check your own GLB

From a checkout with the project dependencies installed, replace `actor.glb` with your rigged asset. This example selects a human rig with articulated hands.

```sh
python tools/charter_preflight.py --glb actor.glb --archetype hero_face_hands --require-uv --check-rig-deformation
```

Inspect any reported missing joints or texture coordinates in the source model before rebaking. A passing check still leaves three visual questions.

| View | Inspection |
| --- | --- |
| Close | Rotate the head. Look for seams at the ear, hairline and jaw. |
| Full body | Lift an arm past the collar. Watch the sleeve, shoulder plate and fingers where they cross the torso. |
| Gameplay | Render the intended camera at 192 px. Look for the collar separating from the cheek and each boot separating from its shadow. |

## Hand the model to animation

Keep the skin, joint hierarchy, bind transforms and material references together. Compare the source pose with the exported GLB before blending actions. The film uses a walk and sprint from a motion library. At 4.5 seconds the change of pace puts the sleeve fit and coat silhouette under the most visible stress.

## What made the shot

The character began as an original concept. Facet used TRELLIS.2 (MIT) for the body and costume. The finished asset includes fitted face materials and adapted MakeHuman hand geometry from MPFB2 (CC0). Armature (MIT) supplied motion tooling. The art pass used glb-to-2p5d and a custom procedural causeway. Only the rendered film and a still frame are distributed here. The coat has no cloth simulation and the open hands still need a separate contact test.

[Trace the stride in Armature](https://mcp-tool-shop-org.github.io/armature/handbook/crossing/)
