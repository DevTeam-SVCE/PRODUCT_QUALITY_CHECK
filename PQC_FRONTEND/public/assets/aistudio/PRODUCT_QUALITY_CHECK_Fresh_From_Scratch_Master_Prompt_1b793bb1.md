# MASTER BUILD PROMPT — PRODUCT QUALITY CHECK
## Fresh, standalone frontend application for industrial part inspection

**Role:** Act as a senior frontend engineer, product designer and 3D web experience developer specialising in industrial inspection and manufacturing software.

**Build objective:** Create a complete, polished, responsive and interactive frontend application named **PRODUCT QUALITY CHECK** from a clean frontend project. This is a fresh frontend build, not a redesign of an existing frontend. The Python inspection backend already exists separately and will be connected later by another developer.

**Primary audience:** Hardware manufacturing companies, production engineers and quality-control inspectors.

**Delivery target:** Aim for a complete AI-assisted frontend prototype in approximately 10 hours. Prioritise a coherent end-to-end application over decorative extras. Do not claim that a production-ready backend integration or dimensionally accurate CAD model has been delivered.

---

# 0. SOURCE AND REQUIREMENT PRIORITY

Use the supplied materials for different purposes:

1. **This written prompt:** The authoritative functional and technical specification. Where older references conflict with this prompt, follow this prompt.
2. **Latest screen recordings and screenshots:** Visual and interaction references for the public site, application navigation, dashboard style, workflow and 3D/exploded-view presentation. Treat them as references, not as content to reproduce pixel-for-pixel.
3. **Audio recordings attached by the user, if accessible in this tool:** Listen to them and incorporate any additional requirements that do not conflict with this written specification. If the tool cannot access or understand an audio file, say so and request a transcript; do not invent what was said.
4. **Industrial Precision / Light Theme PDF:** Source of truth for the light-theme brand palette and visual treatment.
5. **GitHub backend repository and its eight hardware photographs:** Use the repository as a read-only source for understanding the actual hardware geometry. The photographs are modelling references only. They must NOT appear as website gallery images or decorative content.
6. **VisiMetrix dashboard screenshot:** Use it as visual inspiration for a technically credible industrial interface, but follow the dashboard simplification requirements below. Do not recreate unsupported CMM/VMM functionality.

If any supplied recording, PDF, image or repository file cannot be accessed, clearly identify what could not be inspected. Do not pretend to have inspected unavailable material.

---

# 1. PROJECT AND BACKEND BOUNDARIES

## 1.1 Product purpose

PRODUCT QUALITY CHECK is an industrial part-quality inspection application for machined and sheet-metal components. The intended workflow uses:

- A **STEP/STP 3D reference model** for the part.
- A photograph of the physical part, captured using a camera or selected from the user's device.
- An inspection process that will later be connected to the existing Python backend.
- Results supplied by the backend, including matched/mismatched features, measurements, deviations, annotated images and an overall verdict.

The application should communicate precision, clarity, traceability and ease of operation. Use natural, technically appropriate language. Avoid generic AI marketing copy and exaggerated claims.

Suggested public-facing copy:

**Heading:** “Know whether your parts meet the requirements.”

**Supporting text:** “Use a STEP model as the reference, capture the physical part and review the inspection results in one place.”

## 1.2 Existing backend is separate and read-only

Existing backend repository:

`https://github.com/DevTeam-SVCE/PRODUCT_QUALITY_CHECK`

The backend is not part of this frontend build. Do not edit, delete, rename, migrate, overwrite or push changes to that repository. Do not alter Python files, inspection algorithms, configuration files, drawings, output folders, databases or existing data.

Create a completely separate frontend project. The intended frontend repository is:

`PRODUCT_QUALITY_CHECK_FRONTEND`

The frontend repository may be public, as requested by the owner. Never include API keys, passwords, private credentials, `.env` files or private user information in the public repository.

## 1.3 No backend integration in this task

Do not connect to the Python backend, create a database, set up Firebase, configure Gemini APIs, create server routes or make real inspection API calls. A separate developer will handle backend integration later.

However, make the frontend **integration-ready**:

- Use TypeScript interfaces/types for uploaded files, inspection jobs, processing states, inspection results, feature results and report metadata.
- Keep mock/demo data in a separate folder and out of UI components.
- Use a replaceable data-provider/service-adapter layer.
- Keep API endpoint configuration out of components.
- Make result views render data objects supplied by a provider, rather than assuming fixed values or fixed feature counts.
- Document the integration boundary and unresolved backend contract questions in `BACKEND_INTEGRATION_NOTES.md`.

**Important compatibility note:** The previously supplied backend description refers to a drawing/DXF-oriented pipeline, while this updated frontend requirement explicitly removes DXF and requires STEP/STP upload. Do not silently reintroduce DXF into the user interface and do not claim the current backend already supports STEP processing. Build the requested STEP upload UI and typed integration boundary. Record that the integration developer must confirm the backend's STEP/STP support and define the adapter/contract before connecting it.

---

# 2. FRONTEND TECHNOLOGY

Create a fresh frontend using this stack unless the selected AI tool has a documented limitation. Do not migrate the project to an unrelated framework.

- React
- TypeScript
- Vite
- Tailwind CSS
- React Router
- shadcn/ui
- Recharts (only where a chart is genuinely useful and real/approved data exists)
- Three.js
- React Three Fiber
- `@react-three/drei`
- GSAP and ScrollTrigger
- Framer Motion
- Lucide React icons

Use current stable compatible package versions. Avoid unnecessary dependencies. Keep components reusable, typed and maintainable.

Suggested project structure:

```text
src/
  app/
  components/
    navigation/
    layout/
    ui/
    3d/
    inspection/
    uploads/
    results/
  pages/
    public/
    auth/
    dashboard/
    inspection/
    history-reports/
    settings/
  features/
    step-upload/
    camera-capture/
    results/
  data/
    providers/
    adapters/
  mocks/
  types/
  hooks/
  i18n/
  styles/
public/
  assets/
    brand/
    3d/
```

The structure can be adjusted if a simpler architecture is more appropriate, but keep mock data, service adapters, types and UI components separate.

---

# 3. BRAND AND VISUAL DESIGN

## 3.1 Brand identity

Product name: **PRODUCT QUALITY CHECK**

Tagline: **Inspect. Measure. Validate Quality.**

Design direction: industrial precision, graphite, muted teal, titanium and clean technical typography.

The public marketing website should use the light theme. Keep the overall application consistent with the supplied Industrial Precision / Light Theme PDF. The authenticated dashboard may use restrained graphite/navy visual panels inspired by the VisiMetrix screenshot, but it must remain consistent with the brand and readable. Do not add a theme switcher unless specifically requested.

## 3.2 Exact colour palette

| Role | HEX | Use |
|---|---|---|
| Main background | `#F2F5F7` | Page canvas |
| Card surface | `#FFFFFF` | Panels, cards and modals |
| Secondary surface | `#E9EFF2` | Input backgrounds and secondary panels |
| Primary teal | `#087E8B` | Main actions, links and selected states |
| Primary hover | `#066875` | Hover and pressed actions |
| Main heading | `#17232D` | Headings |
| Body text | `#455563` | Main body copy |
| Secondary text | `#647586` | Metadata and hints |
| Borders | `#DCE3E8` | Dividers and outlines |
| Disabled | `#AAB6C0` | Inactive controls |
| Metallic silver | `#B8C2CC` | Hardware illustration |
| Steel grey | `#8495A5` | Secondary technical graphics |
| Teal highlight | `#35D0BE` | Restrained 3D and diagram accents |

Status colours:

| Status | Colour |
|---|---|
| OK | Green `#16A36A` |
| DETECTED | Yellow-green; use a readable accessible yellow-green tone |
| DEVIATES | Red `#DC5454` |
| MISSING | Magenta |
| NOT MEASURED | Grey `#8495A5` |
| Information | Blue `#3985D6` |

Always display status text or an icon in addition to colour. Do not communicate inspection meaning through colour alone.

## 3.3 Overall design rules

- Professional industrial software, not a generic SaaS template or gaming interface.
- Clear typography, consistent spacing and strong information hierarchy.
- Muted teal/green accents, subtle borders and carefully used rounded corners.
- Use technical grids, measurement lines and CAD-inspired annotations sparingly.
- Avoid card overload, excessive gradients, decorative clutter, excessive empty space and repetitive CTAs.
- All controls must have a clear purpose and visible interaction states.
- Do not display artificial statistics just to fill space.

---

# 4. ONE PRIMARY 3D SHOWCASE MODEL — NOT FOUR MODELS

This requirement is strict.

Create **one primary 3D hardware showcase model only**. Do not create Model A/B/C/D cards, multiple model selectors, model carousels or model-switching tabs.

Use the most representative circular machined component from the eight actual repository photographs as the geometry reference for this single showcase model. Reuse this same model across the hero, exploded-view and scanning experiences. Different camera angles and animation states are allowed; different selectable showcase models are not.

## 4.1 Repository photos are geometry references ONLY

The public repository contains these reference files:

- `photo1.jpeg`
- `photo2.jpeg`
- `photo3.jpeg`
- `photo4.jpeg`
- `photo5.jpeg`
- `photo6.jpeg`
- `photo7.png`
- `photo8.png`

Repository: `https://github.com/DevTeam-SVCE/PRODUCT_QUALITY_CHECK`

If direct repository inspection is supported, read the photographs in a read-only manner. If not, ask the user to provide the relevant photos. Do not modify the repository.

**Do not display these eight photographs anywhere in the public website or application.** No photo gallery, no “Photo 1” cards, no image carousel, no photo-based background and no sample-photo gallery. Do not copy them into public website assets for display.

Use them only to study visible geometry and guide the 3D model construction.

## 4.2 Geometry accuracy requirements

Before constructing the showcase model, inspect the chosen reference photograph and record a geometry specification:

- Count visible peripheral through-holes individually.
- Record their approximate positions around the part.
- Treat the central bore separately from peripheral holes.
- Identify concentric rings, grooves, counterbore rims and notches without counting them as extra holes.
- Identify the visible outer profile and any visible keyway or opening.
- Preserve asymmetry if the real component is asymmetric.

Do not assume a five-hole pattern, six-hole pattern or any other default. The number and arrangement must be derived from the selected reference photograph. If a hole is obscured or ambiguous, state that limitation and do not invent a confirmed count.

Use actual 3D geometric openings, not black circles painted on a flat disc. Use extruded shapes with holes, CSG or another suitable mesh-construction technique. The central bore and all confirmed peripheral holes must be actual mesh cut-outs.

The photographs are 2D references. They cannot reveal every hidden dimension, depth or internal assembly detail. Use plausible illustrative thickness/depth only where necessary, and do not claim that the generated model is dimensionally verified CAD.

## 4.3 One model, multiple presentations

The same model must be used for:

1. Landing-page rotating hero.
2. Scroll-controlled exploded-view section.
3. Inspection scanning demonstration.
4. Feature callouts and technical annotations.

No model selector or alternate showcase models.

The actual inspection application must still accept different STEP files for different real components. The “one model only” rule applies only to the website's fixed marketing/showcase 3D illustration, not to user-uploaded inspection parts.

---

# 5. PUBLIC WEBSITE

## 5.1 Public navigation

Use a clean horizontal navigation header with a maximum of five primary links:

- Home
- Features
- How It Works
- Technology
- About

Do not add another prominent “Start Inspection” button in the header. Avoid duplicated primary actions. A discreet Login link may be included if needed for the account flow.

Do not use a hamburger menu as the primary desktop navigation.

## 5.2 Hero section

Use natural, technically appropriate copy.

Suggested heading:

**“Know whether your parts meet the requirements.”**

Suggested supporting copy:

“Use a STEP model as the reference, capture the physical part and review the inspection results in one place.”

Include exactly one primary hero action:

**Start Inspection**

Remove the secondary “Explore Technology” button. Do not repeat Start Inspection as another oversized header button.

The 3D flange is the main visual element beside or behind the hero copy. Use a clean light industrial composition, real 3D lighting and restrained teal technical callouts.

## 5.3 Public site sections

Create concise, useful sections:

- Features: what the product helps the operator do.
- How It Works: STEP model → capture part image → inspection processing → results.
- Technology: visual explanation of geometry matching and feature checking without unsupported claims.
- Hardware/inspection visualisation: the single 3D showcase model, exploded view and scanning sequence.
- About: purpose and intended hardware-manufacturing users.

Do not add a gallery of the eight repository reference photographs.

## 5.4 Hover-to-expand paragraphs

Create a reusable `ExpandableParagraph` component for suitable public-site descriptive paragraphs, such as Features, How It Works, Technology and hardware explanations.

Required behaviour:

- Initial state shows only 2–3 lines of text.
- A small downward chevron indicates more text.
- When a mouse pointer enters the text/card area, expand the full paragraph automatically with a smooth height/opacity transition.
- Rotate the chevron upwards when expanded.
- When the pointer leaves, smoothly collapse back to 2–3 lines.
- On touch devices, expand/collapse on tap.
- Support keyboard focus and keyboard activation with appropriate accessible state (`aria-expanded`).
- Avoid sudden page jumps; use a measured/max-height or layout animation.
- Do not apply hover-collapse to measurement tables, forms, critical alerts, result values or other content that must remain readable.

---

# 6. AUTHENTICATED APPLICATION NAVIGATION

## 6.1 Four-item horizontal bottom toolbar

Inside the application workspace, use a persistent, compact horizontal taskbar positioned at the bottom of the viewport or bottom of the app shell.

Exactly four primary destinations:

1. Dashboard
2. New Inspection
3. History & Reports
4. Settings

**New Inspection must be in the middle and visually prioritised.** Use simple consistent icons, readable labels and a clear active state.

Remove completely:

- Hamburger menu.
- Hide Menu button.
- Left-side collapsible sidebar.
- Workspace menu occupying the left side.

The toolbar must not cover page content. Add suitable bottom padding/safe-area spacing. On smaller screens, make it compact and responsive; do not reintroduce a hamburger or cause horizontal overflow.

The public marketing navigation is separate and remains the five-link horizontal header described earlier.

## 6.2 Dashboard: clean and minimal

The dashboard should be a clean workspace focused on starting and navigating an inspection.

Include:

- A concise welcome/title area.
- A clear, prominent New Inspection action.
- A short explanation of the next step.
- A calm, useful empty state when no actual inspection records are available.
- Optionally, a small visual using the single approved 3D showcase model.

Completely remove these dashboard sections:

- Feature Tolerance Analysis graph.
- QC Feature Breakdown.
- Error & Mismatch Log.
- Recent Inspection Activity table and its demo records.
- Unnecessary numerical statistics and sample inspection data.

Do not merely hide them while retaining the same clutter. Do not delete real stored records or backend functionality; this is only a dashboard presentation change.

Do not hardcode total inspections, pass rates, mismatch rates, defect counts or placeholder inspection IDs. If actual data is unavailable, show no fabricated statistics.

The user previously liked the technical visual quality of the VisiMetrix-style dashboard reference. Retain professional industrial polish and selective graphite/teal visual treatments if useful, but follow this clean minimal dashboard content specification. Do not invent CMM/VMM machine-control features.

---

# 7. LOGIN AND SIGNUP

Provide professional Login and Sign Up screens if account entry is part of the application flow.

Include:

- Email field.
- Password field with show/hide.
- Basic client-side validation.
- Confirm password on signup.
- Forgot password presentation.
- Clear error and success UI states.

These are frontend-only forms. Do not claim real authentication or persist credentials. Do not add Firebase or an auth provider. The future integration developer will connect actual authentication.

---

# 8. NEW INSPECTION — SEQUENTIAL WORKFLOW

This is one of the most important parts of the application.

The workflow must be sequential. Do not display the STEP upload panel and camera capture panel together on one screen. Each stage has its own dedicated page/state.

Use the page heading:

**“Start an Inspection”**

Supporting text:

“Upload the STEP reference model first. Next, capture an image of the part to begin the quality check.”

Avoid long generic explanations and repetitive wording.

## Stage 1 — Upload STEP Model

The first screen contains only the STEP model upload task.

Heading:

**“Upload STEP Model”**

Accepted file extensions:

- `.step`
- `.stp`

Remove all DXF functionality from the frontend:

- No DXF upload.
- No 2D engineering drawing upload.
- No DXF labels, validation, controls or options.
- Do not use “Drawing-Based Inspection” or “Engineering Drawing Inspection” as user-facing workflow terminology.

The upload panel should include:

- Clear drag-and-drop area if supported.
- Browse/Choose File button.
- Accepted format note: STEP/STP only.
- Selected file name and size.
- File validation feedback.
- Replace/remove options when appropriate.
- Upload/ready status.

Do not show camera controls on this screen. Do not start inspection simply because a file is selected.

### Successful STEP stage transition

After the STEP file has genuinely reached a successful upload/acceptance state, show:

**“STEP model uploaded successfully. You can now capture the part image.”**

Then automatically transition to Stage 2 while preserving the STEP file reference and workflow state.

The transition must occur after a successful upload result, not merely after the user selects a local file.

Because this deliverable is frontend-only, use a clearly labelled mock upload adapter to simulate the upload lifecycle for demonstration. Do not claim that a server has received the file. When the real backend is connected, the same transition must be triggered only by the backend's successful upload response.

Handle invalid format, oversized file where a limit is defined, read failure, cancellation and upload error states.

## Stage 2 — Capture Part Image

This is a separate, spacious screen. Do not show the STEP upload panel alongside the camera panel.

Heading:

**“Capture Part Image”**

Supporting text:

“Position the part correctly and capture a clear image, or upload an existing photograph.”

The camera preview must be the main focus:

- Large, centred preview area.
- Use available viewport space.
- Sufficient breathing room.
- Clear camera instructions.
- Prominent capture controls.
- Clear camera status and permission feedback.

Offer exactly two clear methods:

1. **Capture Image** — use the connected camera via browser camera permission where supported.
2. **Upload Image** — choose an existing photograph from the device.

Supported image formats should include JPG, JPEG and PNG. Only add WEBP if it is compatible with the intended backend pipeline; otherwise do not advertise it.

Camera requirements:

- Request browser camera permission appropriately.
- Show a useful camera permission denied state.
- Show camera unavailable/disconnected state.
- Allow retry.
- If camera access fails, the user must still be able to use Upload Image.
- Do not fake a live camera feed if no camera exists. A labelled preview/placeholder is acceptable.

After capture or image selection:

- Show the actual selected/captured image preview.
- Allow retake, replace and remove.
- Preserve the STEP file state from Stage 1.
- Provide a clear Continue to Inspection action.

The STEP upload panel must not reappear on this screen. A small non-intrusive “STEP model ready” status indicator is acceptable.

## Stage 3 — Continue to Inspection

After the user has both a valid STEP reference file and a captured/selected part image, enable the next action.

The frontend may display a processing/workflow shell with loading, processing, success and error states, but it must not claim a real inspection occurred without backend processing.

For this frontend-only build, use an isolated mock adapter or a clear “Ready for backend inspection” placeholder. Do not generate fake measurements, percentages or verdicts by default.

---

# 9. INSPECTION RESULTS — DYNAMIC, BACKEND-READY

Create a results interface designed to render whatever structured inspection result the backend eventually provides.

Do not assume a fixed number of holes, a fixed number of features or fixed image layout.

Support:

- Matched features.
- Mismatched features.
- Missing features.
- Unknown/extra features where supplied by the result.
- Not-measured features.
- Nominal dimensions.
- Measured dimensions.
- Deviations.
- Dimensional tolerances.
- Detection tolerances if supplied.
- Measurement uncertainty if supplied.
- Feature coordinates/positions.
- Measurement method/notes if supplied.
- Original/annotated image URLs or local image references supplied by the result.
- STEP model reference metadata.
- Overall inspection verdict.
- Report metadata and export availability.

Use these feature statuses and meanings when supplied by the backend:

| Status | Meaning |
|---|---|
| OK | Feature found and within dimensional tolerance |
| DETECTED | Feature found at the expected location but outside tolerance or too close to confirm |
| DEVIATES | Something exists but is beyond detection tolerance in position or size |
| MISSING | Nothing found at the expected location |
| NOT MEASURED | Listed but not measurable from the available view |

Overall verdicts, if supplied:

- PERFECT
- NOT CONFIRMED
- MISMATCH

Do not calculate or invent a verdict from incomplete information unless the backend contract explicitly instructs the frontend to do so.

Where supported by result data, selecting a feature in the table should highlight its corresponding location on the annotated image. If coordinates or marker IDs are not supplied, show the feature row without inventing a location.

Measurement uncertainty, soft-wall notes and guard-band explanations should only be shown where the backend result contains those fields or where clearly marked static educational help is appropriate. Do not invent measured uncertainty values.

---

# 10. HISTORY & REPORTS — ONE PRIMARY DESTINATION

Do not create separate primary navigation destinations for History, Analysis and Reports.

Create one screen called:

**History & Reports**

Use internal tabs or sections such as:

- History
- Analysis
- Reports

Features:

- Searchable inspection history.
- Date filtering where dates exist.
- Status filtering where status exists.
- Part/inspection identification.
- Overall verdict.
- Open selected inspection details.
- Feature-level analysis for an available result.
- Deviation/tolerance visualisation only when data exists.
- Annotated image viewer.
- CSV/JSON report actions only when a valid report/data object exists.

If no records are available, show a clean empty state explaining how to start the first inspection. Do not show fabricated inspection IDs, rows, percentages or graphs.

Analysis is a section within History & Reports, not a separate taskbar item. Reports are accessible within the same screen or selected inspection details.

---

# 11. SETTINGS AND LANGUAGE

Create a concise Settings screen. Include available profile/display/language preferences without adding unnecessary controls that imply backend functionality.

Support three interface languages:

1. English (default)
2. Kannada
3. Hindi

Use a central translation dictionary/i18n structure. Translate navigation, headings, buttons, form labels, statuses, validation messages, empty states and primary user-facing copy. Do not merely change the language label while leaving the interface in English.

---

# 12. DATA ARCHITECTURE — NO HARDCODED RESULTS OR PERCENTAGES

This is mandatory.

Do not hardcode inspection results, statistics, percentages, tolerance measurements, defect counts, verdicts or fake recent activity inside UI components.

- Store fixtures only in `src/mocks/`.
- Create typed domain models in `src/types/`.
- Create a replaceable provider/adapter in `src/data/`.
- Components must consume provider data/props.
- Derive summaries from available records only when the data is complete enough and the calculation is appropriate.
- Do not generate random values to make the UI appear live.
- Mark any optional demonstration fixture visibly as `DEMO DATA`.
- Default dashboard/history state should be empty rather than filled with fabricated records.
- Use `—` or “Not available” where a value is absent.

Suggested types include (adapt as needed):

- `StepReferenceFile`
- `PartImageFile`
- `InspectionJob`
- `InspectionProcessingState`
- `InspectionFeatureResult`
- `InspectionAnnotatedImage`
- `InspectionResult`
- `InspectionHistoryRecord`
- `InspectionReport`
- `ApiResult<T>` or equivalent provider result wrapper

Keep the provider interface ready to replace the mock provider with a real API adapter later, without rewriting page components.

---

# 13. LOADING, PROCESSING, SUCCESS, ERROR AND EMPTY STATES

Every asynchronous-looking workflow must have clearly designed states:

- Idle/empty.
- File selected.
- Validating.
- Uploading (mock-labelled until real service integration).
- Upload success.
- Processing (only demo-labelled if simulated).
- Inspection success when a result object exists.
- Error.
- Permission denied.
- Camera unavailable.
- Unsupported file type.
- Partial results.
- No data/empty results.

Do not fabricate numeric progress percentages. Show numeric progress only when supplied by the operation/provider. Otherwise use an indeterminate progress indicator and clear text.

Provide retry/recovery actions where useful. Do not leave a user stuck on an infinite spinner.

---

# 14. ONE 3D HARDWARE SHOWCASE AND REQUIRED ANIMATIONS

The single representative 3D model described in Section 4 is mandatory.

## 14.1 Hero animation

- Genuine 3D geometry, not a static image or CSS-only spinning effect.
- Smooth controlled rotation.
- Realistic brushed aluminium/titanium appearance.
- Reflections and restrained teal lighting.
- Mouse/parallax interaction where appropriate.
- Technical callouts for the real visible geometry.

## 14.2 Exploded-view animation

Use the same primary model. Create an exploded presentation inspired by the supplied recording. Where visually supported, show plausible layers such as fasteners/washers, rings, central bore/keyway, spacer sleeves, shim/gasket and outer collar. Clearly treat hidden/inferred layers as illustrative, not as components proven by the 2D photo.

Use GSAP ScrollTrigger for scroll-controlled separation, rotation, camera movement and reassembly. Add restrained technical labels.

## 14.3 STEP-model / captured-part alignment visualisation

Because the new workflow uses STEP/STP rather than DXF drawings, label this experience as **STEP Model Alignment** or **Reference Model Alignment**, not “Drawing-Based Inspection”.

Demonstrate the conceptual alignment of a STEP reference model with a physical part image:

- Rotation.
- Scale matching.
- Mirroring only if the actual workflow supports it.
- Perspective correction concept.
- Feature marker correspondence.

Do not claim backend alignment has run. Label the marketing animation as an illustrative workflow demonstration.

## 14.4 Scanning animation

Use a scanning line and individual markers to demonstrate outer profile, central bore, peripheral holes, grooves/rings and other relevant features on the same 3D model. The count and arrangement must match the model geometry. Do not add more physical holes than the model contains.

## 14.5 Performance and accessibility

- Lazy-load 3D scenes where possible.
- Avoid unnecessary simultaneous animation loops.
- Provide loading fallback and error fallback.
- Reduce 3D complexity on mobile.
- Respect `prefers-reduced-motion`.
- Keep animations smooth without distracting from the inspection workflow.

---

# 15. PUBLIC COPY AND TERMINOLOGY

Use clear, natural and technically appropriate wording.

Avoid these user-facing terms and features in the new workflow:

- Drawing-Based Inspection.
- Engineering Drawing Inspection.
- DXF upload.
- 2D drawing upload.

Use:

- Machine Inspection.
- Part Inspection.
- Product Quality Check.
- Quality Inspection.
- STEP Model.
- Reference Model.
- Capture Part Image.
- Inspection Results.

Do not repeatedly say “AI-powered” or use exaggerated claims. Explain what the application does in practical language.

---

# 16. RESPONSIVE DESIGN

Support desktop, laptop, tablet and mobile.

- Public navigation remains compact and usable.
- App bottom taskbar remains visible without covering content.
- Four taskbar items must fit or adapt cleanly at smaller widths; no horizontal overflow.
- STEP upload panel should remain clear and usable on mobile.
- Camera preview should remain large enough and adapt proportionally.
- Result images and tables must not overflow the viewport.
- On mobile, use accessible stacked layouts and tap interactions.
- Avoid unnecessary horizontal page scrolling.

---

# 17. ACCESSIBILITY AND QUALITY

- Semantic headings and landmarks.
- Keyboard-operable navigation and forms.
- Accessible labels for all fields and icon buttons.
- Visible focus states.
- `aria-expanded` for expandable paragraphs.
- Sufficient text/status contrast.
- Reduced-motion alternative.
- Useful empty/error messages.
- No dead buttons or decorative controls pretending to work.

---

# 18. README AND HANDOFF

Create a professional `README.md` for the independent frontend repository. Include:

- Product overview.
- Key frontend features.
- Frontend technology stack.
- Local setup and run commands.
- Build command.
- Clear note that backend integration is pending and mock provider is used where applicable.
- Separate backend repository link.
- No secrets or private credentials.

Create `BACKEND_INTEGRATION_NOTES.md` describing:

- STEP/STP file upload handoff.
- Captured/selected part-image handoff.
- Expected upload success/error response boundary.
- Inspection job/processing state boundary.
- Dynamic inspection-result object expected by the UI.
- Annotated image reference handling.
- History/report data boundary.
- The unresolved question of whether the existing Python backend supports STEP/STP input, given previously shared backend details mention DXF-oriented drawing processing.

Do not invent endpoint URLs. Use clearly marked placeholders/interfaces until the integration developer defines the contract.

---

# 19. TESTING AND ACCEPTANCE CHECKLIST

Before declaring the frontend complete, verify the following.

## Project and safety

- [ ] Fresh independent frontend project created.
- [ ] Existing Python backend repository remains untouched.
- [ ] No backend/API/database integration added.
- [ ] No credentials or `.env` secrets committed.
- [ ] README and integration notes included.

## Public website

- [ ] Horizontal public navigation: Home, Features, How It Works, Technology, About.
- [ ] No duplicate Start Inspection button in the header.
- [ ] Hero has only one primary CTA: Start Inspection.
- [ ] Heading and supporting text use natural technical language.
- [ ] Expandable paragraphs show 2–3 lines initially, expand on hover, collapse on leave, and work by tap/keyboard.

## 3D experience

- [ ] Only one primary showcase model; no A/B/C/D selector or 3D model carousel.
- [ ] Geometry is derived from an actual GitHub reference photograph.
- [ ] Peripheral hole count and placement are based on the selected photo.
- [ ] Central bore is treated separately.
- [ ] Holes are genuine mesh openings, not painted circles.
- [ ] Original eight reference photographs are not displayed on the website.
- [ ] Same model is reused in hero, exploded view and scanning animation.
- [ ] Exploded view and scan animations work.
- [ ] 3D visuals are labelled illustrative where exact hidden dimensions are unknown.

## App navigation and dashboard

- [ ] No hamburger menu or left sidebar.
- [ ] Bottom horizontal taskbar has exactly Dashboard, New Inspection, History & Reports, Settings.
- [ ] New Inspection is centred/prioritised.
- [ ] No horizontal overflow or covered content.
- [ ] Dashboard has no Feature Tolerance Analysis graph, QC Feature Breakdown, Error & Mismatch Log or Recent Inspection Activity demo table.
- [ ] No fabricated dashboard statistics or records.
- [ ] Dashboard clearly guides the user to start an inspection.

## New Inspection workflow

- [ ] Stage 1 accepts `.step` and `.stp` only.
- [ ] No DXF or 2D drawing upload UI or labels.
- [ ] STEP selection alone does not start inspection or auto-advance.
- [ ] Transition occurs only after the upload/provider success state.
- [ ] STEP file state persists into Stage 2.
- [ ] Stage 2 camera screen is separate and spacious.
- [ ] Camera capture uses browser permission where available.
- [ ] Image upload supports JPG/JPEG/PNG.
- [ ] Camera failure does not block image upload.
- [ ] Image preview, retake and replace work.
- [ ] Continue is enabled only when both required inputs are ready.

## Results, history and data

- [ ] Results UI supports a variable number of backend-provided features.
- [ ] Results render supplied matched/mismatched features, measurements and annotated images.
- [ ] No hardcoded inspection percentages, measurements or verdicts.
- [ ] Mock data is separate from UI components and clearly labelled.
- [ ] Loading, processing, success, error, partial and empty states exist.
- [ ] History, Analysis and Reports are one top-level destination.
- [ ] No fake history records or charts when data is absent.

## Final quality

- [ ] English, Kannada and Hindi switching works for major UI copy.
- [ ] Desktop, tablet and mobile layouts are usable.
- [ ] Build/type checks pass.
- [ ] No broken routes or dead buttons.
- [ ] Camera permission denial and file validation errors are handled.

---

# 20. IMPLEMENTATION ORDER

Build in this order. Do not spend the entire effort on the landing page.

1. Set up the independent frontend project and design system.
2. Implement public site, horizontal header and expandable paragraphs.
3. Build the one primary 3D showcase model from reference geometry.
4. Add hero rotation, exploded-view and scanning animations.
5. Implement app shell and four-item bottom taskbar.
6. Build minimal dashboard.
7. Build sequential STEP upload → successful upload → camera capture/image upload flow.
8. Build dynamic results UI and typed result models.
9. Build combined History & Reports and Settings.
10. Add multilingual support, responsive states, README, integration notes and testing.

Target approximately 10 hours for the first complete AI-assisted prototype if the tool and available assets permit. Do not sacrifice safety, the sequential inspection workflow or the mandatory single-model geometry to meet the time target. If any requirement cannot be completed, state exactly what is unfinished rather than pretending it works.

---

# FINAL COMMAND

Build the complete **PRODUCT QUALITY CHECK** frontend as a fresh, independent project using the specification above.

This is an industrial inspection application, not a generic dashboard template.

The most important outcomes are:

1. A clean public website with natural technical copy and expandable paragraphs.
2. One realistic 3D showcase component whose hole count and visible geometry are based on the actual GitHub hardware photographs.
3. A professional, minimal dashboard with four-item bottom navigation and no fabricated statistics.
4. A sequential inspection workflow: upload STEP/STP → successful upload → capture or upload part image → continue to inspection.
5. A dynamic results interface ready to display actual backend-provided measurements, feature statuses and annotated images.
6. One combined History & Reports screen.
7. Complete English, Kannada and Hindi UI support.
8. A completely separate frontend that does not alter the Python backend.

Do not return only a plan or wireframe. Implement the working frontend, verify the build and provide a concise handoff summary with run instructions and any remaining integration dependencies.
