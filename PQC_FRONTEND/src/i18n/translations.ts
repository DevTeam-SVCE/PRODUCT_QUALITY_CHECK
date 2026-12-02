import type {
  CoreFeatureStatus,
  LanguageCode,
} from '../types/inspection';

export interface TranslationDictionary {
  brandName: string;
  tagline: string;
  nav: {
    home: string;
    features: string;
    howItWorks: string;
    technology: string;
    about: string;
    login: string;
    homePage: string;
    dashboard: string;
    newInspection: string;
    historyReports: string;
    settings: string;
  };
  publicSite: {
    heroHeading: string;
    heroSupport: string;
    startInspection: string;
    heroViewportCaption: string;
    modelFootnote: string;
    featuresHeading: string;
    featuresSubtitle: string;
    feature1Title: string;
    feature1Body: string;
    feature2Title: string;
    feature2Body: string;
    feature3Title: string;
    feature3Body: string;
    feature4Title: string;
    feature4Body: string;
    howItWorksHeading: string;
    howItWorksSubtitle: string;
    step1Title: string;
    step1Body: string;
    step2Title: string;
    step2Body: string;
    step3Title: string;
    step3Body: string;
    step4Title: string;
    step4Body: string;
    explodedHeading: string;
    explodedSubtitle: string;
    explodedDisclaimer: string;
    explodedSliderLabel: string;
    explodedAssembled: string;
    explodedSeparated: string;
    alignmentHeading: string;
    alignmentSubtitle: string;
    alignmentBody: string;
    alignmentBadge: string;
    scanningHeading: string;
    scanningSubtitle: string;
    scanningBody: string;
    scanToggle: string;
    scanPause: string;
    techHeading: string;
    techSubtitle: string;
    techBody1: string;
    techBody2: string;
    aboutHeading: string;
    aboutBody: string;
    footerNote: string;
    openWorkspace: string;
    moreLabel: string;
    lessLabel: string;
    autoPlayLabel: string;
    pauseLabel: string;
  };
  auth: {
    loginTitle: string;
    loginSubtitle: string;
    signupTitle: string;
    signupSubtitle: string;
    forgotTitle: string;
    forgotSubtitle: string;
    emailLabel: string;
    companyLabel: string;
    companyPlaceholder: string;
    passwordLabel: string;
    confirmPasswordLabel: string;
    termsLabel: string;
    showPassword: string;
    hidePassword: string;
    signInBtn: string;
    createAccountBtn: string;
    sendResetBtn: string;
    forgotLink: string;
    noAccountLink: string;
    haveAccountLink: string;
    backToLogin: string;
    frontendOnlyNote: string;
    validationEmail: string;
    validationCompany: string;
    validationPasswordLength: string;
    validationPasswordMismatch: string;
    validationTerms: string;
    loginSuccess: string;
    signupSuccess: string;
    resetSuccess: string;
  };
  dashboard: {
    title: string;
    subtitle: string;
    primaryAction: string;
    nextStepTitle: string;
    nextStepBody: string;
    emptyTitle: string;
    emptyBody: string;
    referencePreviewTitle: string;
    referencePreviewCaption: string;
    viewHistoryLink: string;
  };
  inspection: {
    pageHeading: string;
    pageSupport: string;
    stage1Indicator: string;
    stage2Indicator: string;
    stage3Indicator: string;
    stage1Heading: string;
    stage1DropPrompt: string;
    stage1ChooseFile: string;
    stage1SampleBtn: string;
    stage1FormatNote: string;
    stage1UnlockNotice: string;
    stage1UnlockQuickBtn: string;
    stage1SelectedLabel: string;
    stage1SizeLabel: string;
    stage1UploadBtn: string;
    stage1ReplaceBtn: string;
    stage1RemoveBtn: string;
    stage1CancelBtn: string;
    stage1UploadingMock: string;
    stage1SuccessMessage: string;
    stage1ErrorDxf: string;
    stage1ErrorFormat: string;
    stage1ErrorEmpty: string;
    stage1ErrorTooLarge: string;
    stage1ErrorGeneric: string;
    stepReadyBadge: string;
    stepMissingBadge: string;
    stepScrollBtn: string;
    stepNeededAfterCapture: string;
    stage1ConditionalNote: string;
    quickCaptureHeading: string;
    quickCaptureSupport: string;
    autoCaptureLabel: string;
    autoCaptureCountdown: string;
    stage2Heading: string;
    stage2Support: string;
    methodCapture: string;
    methodUpload: string;
    cameraStartBtn: string;
    cameraCaptureBtn: string;
    cameraWarmingBtn: string;
    cameraStopBtn: string;
    cameraRetryBtn: string;
    cameraPermissionDenied: string;
    cameraUnavailable: string;
    cameraBusy: string;
    cameraInsecureContext: string;
    cameraIdleHelp: string;
    uploadImageBtn: string;
    uploadImageQuickBtn: string;
    useSampleImageBtn: string;
    imageFormatNote: string;
    imageRetakeBtn: string;
    imageReplaceBtn: string;
    imageRemoveBtn: string;
    imageErrorFormat: string;
    zoomInLabel: string;
    zoomOutLabel: string;
    zoomResetLabel: string;
    backToStepBtn: string;
    continueBtn: string;
    stage3Heading: string;
    stage3Processing: string;
    stage3AwaitingTitle: string;
    stage3AwaitingBody: string;
    stage3LoadDemoBtn: string;
    stage3StartAnotherBtn: string;
    stage3BackToImageBtn: string;
  };
  results: {
    heading: string;
    demoBanner: string;
    partLabel: string;
    stepFileLabel: string;
    verdictLabel: string;
    featuresCountLabel: string;
    annotatedViewTitle: string;
    annotatedViewHint: string;
    noImageAvailable: string;
    featureTableTitle: string;
    colFeature: string;
    colStatus: string;
    colNominal: string;
    colMeasured: string;
    colDeviation: string;
    colTolerance: string;
    colUncertainty: string;
    colNotes: string;
    notAvailable: string;
    exportCsv: string;
    exportJson: string;
    printReport: string;
    guardBandTitle: string;
    softWallTitle: string;
    cantVerifyLabel: string;
    toleranceConfigTitle: string;
    warningsTitle: string;
    clearSelection: string;
  };
  history: {
    title: string;
    subtitle: string;
    tabHistory: string;
    tabAnalysis: string;
    tabReports: string;
    searchPlaceholder: string;
    allVerdicts: string;
    dateFrom: string;
    dateTo: string;
    clearFilters: string;
    emptyTitle: string;
    emptyBody: string;
    startFirstBtn: string;
    loadDemoBtn: string;
    clearDemoBtn: string;
    openDetailsBtn: string;
    analysisEmptyTitle: string;
    analysisEmptyBody: string;
    analysisChartTitle: string;
    reportsEmptyTitle: string;
    reportsEmptyBody: string;
  };
  settings: {
    title: string;
    subtitle: string;
    languageSectionTitle: string;
    languageSectionDesc: string;
    languageLabel: string;
    profileSectionTitle: string;
    operatorNameLabel: string;
    stationLabel: string;
    unitsLabel: string;
    reducedMotionLabel: string;
    saveBtn: string;
    savedMessage: string;
    demoSectionTitle: string;
    demoSectionDesc: string;
  };
  statuses: Record<CoreFeatureStatus | 'UNKNOWN', string>;
  /** Labels of the backend's QC verdicts (result_status) and of inspections without one. */
  verdicts: Record<'PASS' | 'REJECT' | 'NEEDS_REVIEW' | 'DETECTION_ONLY' | 'NOT_EVALUATED', string>;
}

export const TRANSLATIONS: Record<LanguageCode, TranslationDictionary> = {
  en: {
    brandName: 'PRODUCT QUALITY CHECK',
    tagline: 'Inspect. Measure. Validate Quality.',
    nav: {
      home: 'Home',
      features: 'Features',
      howItWorks: 'How It Works',
      technology: 'Technology',
      about: 'About',
      login: 'Login',
      homePage: 'Home Page',
      dashboard: 'Dashboard',
      newInspection: 'Inspect Part',
      historyReports: 'History & Reports',
      settings: 'Settings',
    },
    publicSite: {
      heroHeading: 'Know whether your parts meet the requirements.',
      heroSupport:
        'Use a DXF or JSON drawing as the reference, capture the physical part and review the inspection results in one place.',
      startInspection: 'Start Inspection',
      heroViewportCaption:
        'Interactive 3D showcase derived from machined circular housing geometry (illustrative depth proportions)',
      modelFootnote:
        'Illustrative 3D representation based on visible housing features. Not a dimensionally verified CAD model.',
      featuresHeading: 'Built for production quality teams',
      featuresSubtitle:
        'A focused workflow that connects 3D reference geometry with physical part capture.',
      feature1Title: 'STEP Reference Upload',
      feature1Body:
        'Upload .step or .stp reference assemblies before imaging the physical part. Explicit file validation prevents incompatible formats from entering the inspection queue and preserves reference metadata across stages.',
      feature2Title: 'Guided Part Image Capture',
      feature2Body:
        'Capture physical machined or sheet-metal parts directly from a connected inspection camera or select high-resolution JPG or PNG photographs from local storage with clear permission and fallback states.',
      feature3Title: 'Feature-Level Status & Tolerances',
      feature3Body:
        'Inspect variable feature lists supplied by the inspection engine, comparing nominal dimensions, measured values, deviations, and dimensional tolerances with both text labels and status icons.',
      feature4Title: 'Unified History & Reports',
      feature4Body:
        'Review past inspection records, feature deviation charts, and annotated inspection overlays in one consolidated workspace, with structured CSV and JSON exports whenever verified result data exists.',
      howItWorksHeading: 'How It Works',
      howItWorksSubtitle:
        'Four sequential steps from 3D reference geometry to traceable inspection output.',
      step1Title: '01. Upload STEP Model',
      step1Body:
        'Select and validate your .step or .stp part model. The workflow waits for confirmed upload acceptance before advancing to physical capture.',
      step2Title: '02. Capture Part Image',
      step2Body:
        'Position the machined or sheet-metal component under even lighting and capture a clear photograph, or upload an existing JPG/PNG image.',
      step3Title: '03. Inspection Processing',
      step3Body:
        'The inspection service aligns the physical part view against reference geometry, detects bores, peripheral holes, and outer profiles, and evaluates tolerances.',
      step4Title: '04. Review & Export Results',
      step4Body:
        'Examine matched, deviating, missing, or unmeasured features side by side with annotated visual overlays and export traceable CSV or JSON reports.',
      explodedHeading: 'Component Layer Breakdown',
      explodedSubtitle:
        'Scroll or scrub to inspect the machined housing structure and illustrative mating layers.',
      explodedDisclaimer:
        'Outer flange geometry is based on reference photographs; internal spacer, seal, and fastener layers are illustrative.',
      explodedSliderLabel: 'Assembly Separation',
      explodedAssembled: 'Assembled',
      explodedSeparated: 'Exploded',
      alignmentHeading: 'STEP Model Alignment',
      alignmentSubtitle:
        'Conceptual workflow demonstration showing how a 3D STEP reference aligns to a captured part image.',
      alignmentBody:
        'Before measuring individual bores and peripheral holes, the inspection pipeline resolves orientation, scale correspondence, and perspective projection between the STEP model features and the captured photograph. This interactive view is an illustrative workflow demonstration.',
      alignmentBadge: 'Illustrative Workflow Demonstration',
      scanningHeading: 'Feature Scanning Sequence',
      scanningSubtitle:
        'Visualising detection across the central bore, 19 peripheral rim holes, 3 internal pocket holes, and rim notch.',
      scanningBody:
        'The scan sweep highlights individual machined openings in exact geometric correspondence with the circular housing reference model, verifying presence, location, and boundary edges across all three flange sectors without adding unverified features or synthetic holes.',
      scanToggle: 'Start Scan Preview',
      scanPause: 'Pause Scan',
      techHeading: 'Inspection Methodology',
      techSubtitle:
        'Designed for transparent, operator-verifiable metrology rather than opaque black-box scores.',
      techBody1:
        'Every reported measurement pairs nominal dimensions with measured values, signed deviations, and explicit feature states (OK, DETECTED, DEVIATES, MISSING, or NOT MEASURED). When measurement uncertainty or guard-band notes are provided by the backend, they appear directly beside the affected feature.',
      techBody2:
        'The frontend separates STEP reference handling, camera capture, and result rendering behind typed service adapters so your engineering team can connect the Python inspection backend without rewriting UI screens.',
      aboutHeading: 'Purpose & Intended Users',
      aboutBody:
        'PRODUCT QUALITY CHECK is designed for hardware manufacturing companies, production engineers, and quality-control inspectors checking machined flanges, brackets, and sheet-metal assemblies against engineering references.',
      footerNote:
        'PRODUCT QUALITY CHECK — Standalone frontend prototype. Backend integration pending.',
      openWorkspace: 'Open Inspection Workspace',
      moreLabel: 'More',
      lessLabel: 'Less',
      autoPlayLabel: 'Auto-Play',
      pauseLabel: 'Pause',
    },
    auth: {
      loginTitle: 'Sign in to Inspection Workspace',
      loginSubtitle: 'Enter your operator credentials to access the quality workspace.',
      signupTitle: 'Create Operator Account',
      signupSubtitle: 'Set up a local profile for frontend workspace preview.',
      forgotTitle: 'Reset Password',
      forgotSubtitle: 'Enter your work email to preview the password reset workflow.',
      emailLabel: 'Work Email',
      companyLabel: 'Company / Facility Name',
      companyPlaceholder: 'Precision Machining Pvt. Ltd.',
      passwordLabel: 'Password',
      confirmPasswordLabel: 'Confirm Password',
      termsLabel: 'I accept the workspace preview terms and data-handling notice.',
      showPassword: 'Show password',
      hidePassword: 'Hide password',
      signInBtn: 'Sign In',
      createAccountBtn: 'Create Account',
      sendResetBtn: 'Send Reset Instructions',
      forgotLink: 'Forgot password?',
      noAccountLink: 'Need an account? Sign up',
      haveAccountLink: 'Already have an account? Sign in',
      backToLogin: 'Back to Sign In',
      frontendOnlyNote:
        'Frontend-only form preview. Authentication will be connected to your backend service during integration.',
      validationEmail: 'Please enter a valid work email address.',
      validationCompany: 'Please enter your company or facility name.',
      validationPasswordLength: 'Password must be at least 8 characters.',
      validationPasswordMismatch: 'Passwords do not match.',
      validationTerms: 'Please accept the terms before creating an account.',
      loginSuccess: 'Signed in locally. Redirecting to workspace...',
      signupSuccess: 'Account form validated locally. Redirecting to workspace...',
      resetSuccess: 'If this address is registered, reset instructions would be sent by the backend.',
    },
    dashboard: {
      title: 'Inspection Workspace',
      subtitle: 'Capture physical parts and check them against their DXF or JSON drawing.',
      primaryAction: 'Inspect Part',
      nextStepTitle: 'Next Step',
      nextStepBody:
        'Capture or upload a photograph of the part, optionally with its DXF or JSON drawing. Without a drawing the result is DETECTION ONLY.',
      emptyTitle: 'No inspection records loaded',
      emptyBody:
        'Completed inspections will appear in History & Reports once the inspection backend is connected or a demonstration result is loaded.',
      referencePreviewTitle: 'Reference Showcase Model',
      referencePreviewCaption: 'Circular machined housing · 19 peripheral holes · 3 pocket holes · central bore',
      viewHistoryLink: 'Open History & Reports',
    },
    inspection: {
      pageHeading: 'Start an Inspection',
      pageSupport:
        'Capture or upload your part image directly above, or scroll down to choose its DXF or JSON drawing (STEP is not supported yet).',
      stage1Indicator: '1. Upload STEP Model',
      stage2Indicator: '2. Capture Part Image',
      stage3Indicator: '3. Inspection Processing',
      stage1Heading: 'Upload STEP Model',
      stage1DropPrompt: 'Drag and drop your STEP/STP file here, or browse from your device.',
      stage1ChooseFile: 'Choose STEP File',
      stage1SampleBtn: 'Load Sample .STEP',
      stage1FormatNote: 'Accepted formats: .step, .stp only (max 100 MB)',
      stage1UnlockNotice: 'Upload a .step or .stp model below first to open Capture Part Image.',
      stage1UnlockQuickBtn: 'Load Sample .STEP & Open Capture',
      stage1SelectedLabel: 'Selected file',
      stage1SizeLabel: 'File size',
      stage1UploadBtn: 'Upload Reference Model',
      stage1ReplaceBtn: 'Replace File',
      stage1RemoveBtn: 'Remove',
      stage1CancelBtn: 'Cancel Upload',
      stage1UploadingMock: 'Simulating STEP reference upload (mock adapter)...',
      stage1SuccessMessage: 'STEP model uploaded successfully. You can now capture the part image.',
      stage1ErrorDxf:
        'DXF files are not accepted in this workflow. Please select a 3D .step or .stp reference file.',
      stage1ErrorFormat:
        'Unsupported file format. Only .step and .stp reference models are accepted.',
      stage1ErrorEmpty: 'The selected file is empty (0 bytes). Please choose a valid DXF or JSON drawing.',
      stage1ErrorTooLarge: 'The selected file exceeds the 100 MB frontend validation limit.',
      stage1ErrorGeneric: 'Upload could not be completed. Please try again.',
      stepReadyBadge: 'STEP model ready',
      stepMissingBadge: 'Module STEP matched automatically if on file',
      stepScrollBtn: 'Upload STEP Model Below',
      stepNeededAfterCapture: 'Part image ready for inspection.',
      stage1ConditionalNote: 'If no STEP model is present for this module yet, upload it below.',
      quickCaptureHeading: 'Capture Camera',
      quickCaptureSupport:
        'Enable your camera for direct auto-capture or manual snapshot, or click Upload Image to choose a JPG/PNG file.',
      autoCaptureLabel: 'Auto-Capture',
      autoCaptureCountdown: 'Auto-capturing in',
      stage2Heading: 'Capture Part Image',
      stage2Support:
        'Position the part correctly and capture a clear image, or upload an existing photograph.',
      methodCapture: 'Capture Image',
      methodUpload: 'Upload Image',
      cameraStartBtn: 'Enable Camera',
      cameraCaptureBtn: 'Capture Photo',
      cameraWarmingBtn: 'Warming up camera...',
      cameraStopBtn: 'Stop Camera',
      cameraRetryBtn: 'Retry Camera',
      cameraPermissionDenied:
        'Camera permission was denied by the browser. You can grant camera permission and retry, or use Upload Image below.',
      cameraUnavailable:
        'No active camera was detected in this browser or device. Use Upload Image or Capture Sample Part Photo below.',
      cameraBusy:
        'The camera is currently busy in another tab or application. Close the other camera stream and retry, or upload a photo.',
      cameraInsecureContext:
        'Live browser camera requires HTTPS or localhost (secure context). Use Upload Image below to select a JPG or PNG photograph.',
      cameraIdleHelp:
        'Enable your connected camera for live auto-capture, or click Upload Image to choose a JPG/JPEG/PNG file.',
      uploadImageBtn: 'Upload Image',
      uploadImageQuickBtn: 'Upload Image',
      useSampleImageBtn: 'Capture Sample Part Photo (DEMO)',
      imageFormatNote: 'Supported image formats: JPG, JPEG, PNG (max 25 MB)',
      imageRetakeBtn: 'Retake / Recapture',
      imageReplaceBtn: 'Replace Image',
      imageRemoveBtn: 'Remove Image',
      imageErrorFormat: 'Unsupported image format. Please choose a JPG, JPEG, or PNG file.',
      zoomInLabel: 'Zoom in',
      zoomOutLabel: 'Zoom out',
      zoomResetLabel: 'Reset zoom',
      backToStepBtn: 'Change STEP File',
      continueBtn: 'Continue to Inspection',
      stage3Heading: 'Inspection Workflow Handoff',
      stage3Processing: 'Preparing inspection package (mock frontend adapter)...',
      stage3AwaitingTitle: 'Ready for backend inspection',
      stage3AwaitingBody:
        'Both the STEP reference model and part photograph are validated and packaged. Real measurement extraction and tolerance verdicts require connecting the Python inspection backend.',
      stage3LoadDemoBtn: 'Preview Sample Result Layout (DEMO DATA)',
      stage3StartAnotherBtn: 'Start Another Inspection',
      stage3BackToImageBtn: 'Back to Image Capture',
    },
    results: {
      heading: 'Inspection Results',
      demoBanner: 'DEMO DATA — Illustrative backend response fixture for UI verification only.',
      partLabel: 'Part',
      stepFileLabel: 'STEP Reference',
      verdictLabel: 'Overall Verdict',
      featuresCountLabel: 'Features Evaluated',
      annotatedViewTitle: 'Annotated Part View',
      annotatedViewHint: 'Select a feature row to highlight its marker location when coordinates are provided.',
      noImageAvailable: 'No annotated image returned for this inspection.',
      featureTableTitle: 'Feature Measurement Breakdown',
      colFeature: 'Feature',
      colStatus: 'Status',
      colNominal: 'Nominal',
      colMeasured: 'Measured',
      colDeviation: 'Deviation',
      colTolerance: 'Tolerance',
      colUncertainty: 'Uncertainty',
      colNotes: 'Notes',
      notAvailable: 'Not available',
      exportCsv: 'Export CSV',
      exportJson: 'Export JSON',
      printReport: 'Print Report',
      guardBandTitle: 'Guard-Band Note',
      softWallTitle: 'Soft-Wall & Edge Note',
      cantVerifyLabel: "Can't verify (guard-band)",
      toleranceConfigTitle: 'Backend Tolerance Configuration',
      warningsTitle: 'Inspection Warnings',
      clearSelection: 'Clear highlight',
    },
    history: {
      title: 'History & Reports',
      subtitle: 'Review completed inspections, feature-level deviation analysis, and downloadable reports.',
      tabHistory: 'History',
      tabAnalysis: 'Analysis',
      tabReports: 'Reports',
      searchPlaceholder: 'Search by inspection ID, part name, or STEP filename...',
      allVerdicts: 'All verdicts',
      dateFrom: 'From date',
      dateTo: 'To date',
      clearFilters: 'Clear filters',
      emptyTitle: 'No inspection history available yet',
      emptyBody:
        'Start your first inspection to package a STEP model and part image, or load an optional demonstration fixture to inspect the table and analysis layout.',
      startFirstBtn: 'Start First Inspection',
      loadDemoBtn: 'Load Sample Record (DEMO DATA)',
      clearDemoBtn: 'Clear Demo Records',
      openDetailsBtn: 'Open Inspection Details',
      analysisEmptyTitle: 'Select or load an inspection record for analysis',
      analysisEmptyBody:
        'Feature deviation charts and status breakdowns appear only when structured measurement data is available.',
      analysisChartTitle: 'Feature Deviation vs Tolerance (mm)',
      reportsEmptyTitle: 'No downloadable reports yet',
      reportsEmptyBody:
        'CSV and JSON inspection reports become available once a structured inspection result object is present.',
    },
    settings: {
      title: 'Settings',
      subtitle: 'Manage display language, operator station labels, and demonstration data options.',
      languageSectionTitle: 'Interface Language',
      languageSectionDesc:
        'Switch the entire application interface between English, Kannada, and Hindi.',
      languageLabel: 'Display Language',
      profileSectionTitle: 'Operator & Display Preferences',
      operatorNameLabel: 'Operator Name (Local Display)',
      stationLabel: 'Inspection Station Label',
      unitsLabel: 'Measurement Display Units',
      reducedMotionLabel: 'Minimize 3D motion & scroll animations',
      saveBtn: 'Save Preferences',
      savedMessage: 'Preferences saved locally in browser storage.',
      demoSectionTitle: 'Demonstration Fixture Controls',
      demoSectionDesc:
        'Clear any locally loaded demonstration inspection records from History & Reports.',
    },
    statuses: {
      OK: 'OK',
      DETECTED: 'DETECTED',
      DEVIATES: 'DEVIATES',
      MISSING: 'MISSING',
      'NOT MEASURED': 'NOT MEASURED',
      UNKNOWN: 'UNKNOWN',
    },
    verdicts: {
      PASS: 'PASS',
      REJECT: 'REJECT',
      NEEDS_REVIEW: 'NEEDS REVIEW',
      DETECTION_ONLY: 'DETECTION ONLY',
      NOT_EVALUATED: 'NOT EVALUATED',
    },
  },
  kn: {
    brandName: 'PRODUCT QUALITY CHECK',
    tagline: 'ಪರಿಶೀಲಿಸಿ. ಅಳೆಯಿರಿ. ಗುಣಮಟ್ಟವನ್ನು ದೃಢೀಕರಿಸಿ.',
    nav: {
      home: 'ಮುಖಪುಟ',
      features: 'ವೈಶಿಷ್ಟ್ಯಗಳು',
      howItWorks: 'ಕಾರ್ಯವಿಧಾನ',
      technology: 'ತಂತ್ರಜ್ಞಾನ',
      about: 'ನಮ್ಮ ಬಗ್ಗೆ',
      login: 'ಲಾಗಿನ್',
      homePage: 'ಹೋಮ್ ಪೇಜ್',
      dashboard: 'ಡ್ಯಾಶ್‌ಬೋರ್ಡ್',
      newInspection: 'ಭಾಗ ಪರಿಶೀಲಿಸಿ',
      historyReports: 'ಇತಿಹಾಸ ಮತ್ತು ವರದಿಗಳು',
      settings: 'ಸೆಟ್ಟಿಂಗ್‌ಗಳು',
    },
    publicSite: {
      heroHeading: 'ನಿಮ್ಮ ಭಾಗಗಳು ಗುಣಮಟ್ಟದ ಮಾನದಂಡಗಳಿಗೆ ಸರಿಹೊಂದುತ್ತವೆಯೇ ಎಂದು ತಿಳಿಯಿರಿ.',
      heroSupport:
        'Use a DXF or JSON drawing as the reference, capture the physical part and review the inspection results in one place.',
      startInspection: 'ಪರಿಶೀಲನೆ ಪ್ರಾರಂಭಿಸಿ',
      heroViewportCaption:
        'ಯಂತ್ರೀಕೃತ ವೃತ್ತಾಕಾರದ ಹೌಸಿಂಗ್ ಜ್ಯಾಮಿತಿಯಿಂದ ರಚಿಸಲಾದ ಸಂವಾದಾತ್ಮಕ 3D ಪ್ರದರ್ಶನ',
      modelFootnote:
        'ಗೋಚರಿಸುವ ಹೌಸಿಂಗ್ ಲಕ್ಷಣಗಳ ಆಧಾರದ ಮೇಲೆ ಉದಾಹರಣೆ 3D ಮಾದರಿ. ಇದು ಅಳತೆ-ಪ್ರಮಾಣೀಕೃತ CAD ಮಾದರಿಯಲ್ಲ.',
      featuresHeading: 'ಉತ್ಪಾದನಾ ಗುಣಮಟ್ಟ ತಂಡಗಳಿಗಾಗಿ ನಿರ್ಮಿಸಲಾಗಿದೆ',
      featuresSubtitle:
        '3D ಉಲ್ಲೇಖ ಜ್ಯಾಮಿತಿಯನ್ನು ಭೌತಿಕ ಭಾಗದ ಚಿತ್ರೀಕರಣದೊಂದಿಗೆ ಸಂಪರ್ಕಿಸುವ ಸ್ಪಷ್ಟ ಕಾರ್ಯವಿಧಾನ.',
      feature1Title: 'STEP ಉಲ್ಲೇಖ ಅಪ್‌ಲೋಡ್',
      feature1Body:
        'ಭೌತಿಕ ಭಾಗದ ಚಿತ್ರ ತೆಗೆಯುವ ಮೊದಲು .step ಅಥವಾ .stp ಉಲ್ಲೇಖ ಫೈಲ್‌ಗಳನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ. ಕಟ್ಟುನಿಟ್ಟಾದ ಫೈಲ್ ಪರಿಶೀಲನೆಯು ಅಸಮರ್ಥ ಫಾರ್ಮ್ಯಾಟ್‌ಗಳನ್ನು ತಡೆಯುತ್ತದೆ.',
      feature2Title: 'ಮಾರ್ಗದರ್ಶಿತ ಭಾಗ ಚಿತ್ರ ಸೆರೆಹಿಡಿಯುವಿಕೆ',
      feature2Body:
        'ಸಂಪರ್ಕಿತ ಕ್ಯಾಮೆರಾದಿಂದ ನೇರವಾಗಿ ಭಾಗದ ಚಿತ್ರವನ್ನು ಸೆರೆಹಿಡಿಯಿರಿ ಅಥವಾ ನಿಮ್ಮ ಸಾಧನದಿಂದ ಸ್ಪಷ್ಟವಾದ JPG ಅಥವಾ PNG ಫೋಟೋವನ್ನು ಆಯ್ಕೆಮಾಡಿ.',
      feature3Title: 'ವೈಶಿಷ್ಟ್ಯ-ಮಟ್ಟದ ಸ್ಥಿತಿ ಮತ್ತು ಸಹಿಷ್ಣುತೆ',
      feature3Body:
        'ಬ್ಯಾಕ್‌ಎಂಡ್ ಒದಗಿಸಿದ ಅಳತೆಗಳು, ವ್ಯತ್ಯಾಸಗಳು ಮತ್ತು ಸಹಿಷ್ಣುತೆಗಳನ್ನು ಪಠ್ಯ ಲೇಬಲ್‌ಗಳು ಮತ್ತು ಐಕಾನ್‌ಗಳೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ.',
      feature4Title: 'ಏಕೀಕೃತ ಇತಿಹಾಸ ಮತ್ತು ವರದಿಗಳು',
      feature4Body:
        'ಹಿಂದಿನ ಪರಿಶೀಲನಾ ದಾಖಲೆಗಳು, ವ್ಯತ್ಯಾಸದ ಚಾರ್ಟ್‌ಗಳು ಮತ್ತು ಟಿಪ್ಪಣಿ ಮಾಡಿದ ಚಿತ್ರಗಳನ್ನು ಒಂದೇ ಪರದೆಯಲ್ಲಿ ವೀಕ್ಷಿಸಿ ಹಾಗೂ CSV/JSON ವರದಿಗಳನ್ನು ಡೌನ್‌ಲೋಡ್ ಮಾಡಿ.',
      howItWorksHeading: 'ಕಾರ್ಯವಿಧಾನ',
      howItWorksSubtitle: '3D ಉಲ್ಲೇಖದಿಂದ ಪರಿಶೀಲನಾ ವರದಿಯವರೆಗೆ ನಾಲ್ಕು ಹಂತಗಳು.',
      step1Title: '01. STEP ಮಾದರಿ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
      step1Body:
        'ನಿಮ್ಮ .step ಅಥವಾ .stp ಮಾದರಿಯನ್ನು ಆಯ್ಕೆಮಾಡಿ ಮತ್ತು ಪರಿಶೀಲಿಸಿ. ಯಶಸ್ವಿ ಅಪ್‌ಲೋಡ್ ನಂತರವೇ ಮುಂದಿನ ಹಂತಕ್ಕೆ ತೆರಳಲಾಗುತ್ತದೆ.',
      step2Title: '02. ಭಾಗದ ಚಿತ್ರವನ್ನು ಸೆರೆಹಿಡಿಯಿರಿ',
      step2Body:
        'ಭಾಗವನ್ನು ಸರಿಯಾಗಿ ಇರಿಸಿ ಸ್ಪಷ್ಟ ಚಿತ್ರವನ್ನು ತೆಗೆದುಕೊಳ್ಳಿ ಅಥವಾ ಅಸ್ತಿತ್ವದಲ್ಲಿರುವ JPG/PNG ಫೋಟೋವನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.',
      step3Title: '03. ಪರಿಶೀಲನಾ ಪ್ರಕ್ರಿಯೆ',
      step3Body:
        'ಪರಿಶೀಲನಾ ಸೇವೆಯು ಭೌತಿಕ ಚಿತ್ರವನ್ನು STEP ಜ್ಯಾಮಿತಿಯೊಂದಿಗೆ ಹೊಂದಿಸಿ ರಂಧ್ರಗಳು ಮತ್ತು ಹೊರ ಆಕಾರವನ್ನು ಮೌಲ್ಯಮಾಪನ ಮಾಡುತ್ತದೆ.',
      step4Title: '04. ಫಲಿತಾಂಶ ಮತ್ತು ವರದಿ',
      step4Body:
        'ಹೊಂದಾಣಿಕೆಯಾದ, ವ್ಯತ್ಯಾಸವಿರುವ ಅಥವಾ ಕಾಣೆಯಾದ ವೈಶಿಷ್ಟ್ಯಗಳನ್ನು ಟಿಪ್ಪಣಿ ಚಿತ್ರದೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ ಮತ್ತು CSV/JSON ರಫ್ತು ಮಾಡಿ.',
      explodedHeading: 'ಘಟಕ ಪದರಗಳ ವಿಂಗಡಣೆ',
      explodedSubtitle:
        'ಯಂತ್ರೀಕೃತ ಹೌಸಿಂಗ್ ರಚನೆ ಮತ್ತು ಉದಾಹರಣೆ ಜೋಡಣೆ ಪದರಗಳನ್ನು ನೋಡಲು ಸ್ಕ್ರಾಲ್ ಅಥವಾ ಸ್ಲೈಡ್ ಮಾಡಿ.',
      explodedDisclaimer:
        'ಹೊರ ಫ್ಲೇಂಜ್ ಆಕಾರವು ಉಲ್ಲೇಖ ಫೋಟೋಗಳನ್ನು ಆಧರಿಸಿದೆ; ಒಳಗಿನ ಪದರಗಳು ದೃಶ್ಯ ಉದಾಹರಣೆಯಾಗಿವೆ.',
      explodedSliderLabel: 'ಜೋಡಣೆ ಬೇರ್ಪಡಿಸುವಿಕೆ',
      explodedAssembled: 'ಜೋಡಿಸಿದ ಸ್ಥಿತಿ',
      explodedSeparated: 'ಬೇರ್ಪಡಿಸಿದ ಸ್ಥಿತಿ',
      alignmentHeading: 'STEP ಮಾದರಿ ಹೊಂದಾಣಿಕೆ',
      alignmentSubtitle:
        '3D STEP ಉಲ್ಲೇಖವು ಸೆರೆಹಿಡಿದ ಭಾಗದ ಚಿತ್ರದೊಂದಿಗೆ ಹೇಗೆ ಹೊಂದಿಕೊಳ್ಳುತ್ತದೆ ಎಂಬುದರ ಉದಾಹರಣೆ.',
      alignmentBody:
        'ಪ್ರತಿ ರಂಧ್ರವನ್ನು ಅಳೆಯುವ ಮೊದಲು, ಸಿಸ್ಟಮ್ ಕೋನ, ಪ್ರಮಾಣ ಮತ್ತು ದೃಷ್ಟಿಕೋನವನ್ನು ಉಲ್ಲೇಖ ಮಾದರಿಗೆ ಹೊಂದಿಸುತ್ತದೆ. ಇದು ದೃಶ್ಯ ಪ್ರದರ್ಶನ ಮಾತ್ರ.',
      alignmentBadge: 'ಉದಾಹರಣೆ ಕಾರ್ಯವಿಧಾನ ಪ್ರದರ್ಶನ',
      scanningHeading: 'ವೈಶಿಷ್ಟ್ಯ ಸ್ಕ್ಯಾನಿಂಗ್ ಅನುಕ್ರಮ',
      scanningSubtitle:
        'ಕೇಂದ್ರ ರಂಧ್ರ, 19 ಹೊರ ಅಂಚಿನ ರಂಧ್ರಗಳು, 3 ಆಂತರಿಕ ಪಾಕೆಟ್ ರಂಧ್ರಗಳು ಮತ್ತು ನಾಚ್ ಪರಿಶೀಲನೆ.',
      scanningBody:
        'ಸ್ಕ್ಯಾನ್ ರೇಖೆಯು ವೃತ್ತಾಕಾರದ ಹೌಸಿಂಗ್ ಉಲ್ಲೇಖ ಮಾದರಿಯ ನಿಖರ ಜ್ಯಾಮಿತೀಯ ಸ್ಥಾನಗಳಲ್ಲಿ ಪ್ರತಿಯೊಂದು ರಂಧ್ರವನ್ನು ಗುರುತಿಸುತ್ತದೆ.',
      scanToggle: 'ಸ್ಕ್ಯಾನ್ ಪೂರ್ವವೀಕ್ಷಣೆ ಪ್ರಾರಂಭಿಸಿ',
      scanPause: 'ಸ್ಕ್ಯಾನ್ ವಿರಾಮಗೊಳಿಸಿ',
      techHeading: 'ಪರಿಶೀಲನಾ ವಿಧಾನ',
      techSubtitle: 'ಸ್ಪಷ್ಟ ಮತ್ತು ಪಾರದರ್ಶಕ ಅಳತೆ ವರದಿಗಾಗಿ ವಿನ್ಯಾಸಗೊಳಿಸಲಾಗಿದೆ.',
      techBody1:
        'ಪ್ರತಿಯೊಂದು ಅಳತೆಯು ನಾಮಮಾತ್ರ ಮೌಲ್ಯ, ಅಳೆದ ಮೌಲ್ಯ, ವ್ಯತ್ಯಾಸ ಮತ್ತು ಸ್ಪಷ್ಟ ಸ್ಥಿತಿಯನ್ನು (OK, DETECTED, DEVIATES, MISSING, NOT MEASURED) ತೋರಿಸುತ್ತದೆ.',
      techBody2:
        'ಫ್ರಂಟ್‌ಎಂಡ್ ಟೈಪ್ ಮಾಡಿದ ಸೇವಾ ಅಡಾಪ್ಟರ್‌ಗಳ ಮೂಲಕ Python ಬ್ಯಾಕ್‌ಎಂಡ್ ಏಕೀಕರಣಕ್ಕೆ ಸಿದ್ಧವಾಗಿದೆ.',
      aboutHeading: 'ಉದ್ದೇಶ ಮತ್ತು ಬಳಕೆದಾರರು',
      aboutBody:
        'PRODUCT QUALITY CHECK ಹಾರ್ಡ್‌ವೇರ್ ತಯಾರಕರು, ಉತ್ಪಾದನಾ ಎಂಜಿನಿಯರ್‌ಗಳು ಮತ್ತು ಗುಣಮಟ್ಟ ನಿಯಂತ್ರಣ ಪರಿಶೀಲಕರಿಗಾಗಿ ನಿರ್ಮಿಸಲಾಗಿದೆ.',
      footerNote:
        'PRODUCT QUALITY CHECK — ಸ್ವತಂತ್ರ ಫ್ರಂಟ್‌ಎಂಡ್ ಪ್ರೋಟೋಟೈಪ್. ಬ್ಯಾಕ್‌ಎಂಡ್ ಏಕೀಕರಣ ಬಾಕಿ ಇದೆ.',
      openWorkspace: 'ಪರಿಶೀಲನಾ ಕಾರ್ಯಕ್ಷೇತ್ರ ತೆರೆಯಿರಿ',
      moreLabel: 'ಇನ್ನಷ್ಟು',
      lessLabel: 'ಕಡಿಮೆ',
      autoPlayLabel: 'ಸ್ವಯಂ ಪ್ಲೇ',
      pauseLabel: 'ವಿರಾಮ',
    },
    auth: {
      loginTitle: 'ಪರಿಶೀಲನಾ ಕಾರ್ಯಕ್ಷೇತ್ರಕ್ಕೆ ಸೈನ್ ಇನ್ ಮಾಡಿ',
      loginSubtitle: 'ಗುಣಮಟ್ಟ ಕಾರ್ಯಕ್ಷೇತ್ರವನ್ನು ಪ್ರವೇಶಿಸಲು ನಿಮ್ಮ ವಿವರಗಳನ್ನು ನಮೂದಿಸಿ.',
      signupTitle: 'ಆಪರೇಟರ್ ಖಾತೆ ರಚಿಸಿ',
      signupSubtitle: 'ಫ್ರಂಟ್‌ಎಂಡ್ ಪೂರ್ವವೀಕ್ಷಣೆಗಾಗಿ ಸ್ಥಳೀಯ ಪ್ರೊಫೈಲ್ ಹೊಂದಿಸಿ.',
      forgotTitle: 'ಪಾಸ್‌ವರ್ಡ್ ಮರುಹೊಂದಿಸಿ',
      forgotSubtitle: 'ಪಾಸ್‌ವರ್ಡ್ ಮರುಹೊಂದಿಸುವ ಪ್ರಕ್ರಿಯೆಗಾಗಿ ಇಮೇಲ್ ನಮೂದಿಸಿ.',
      emailLabel: 'ಕೆಲಸದ ಇಮೇಲ್',
      companyLabel: 'ಕಂಪನಿ / ಘಟಕದ ಹೆಸರು',
      companyPlaceholder: 'ನಿಖರ ಯಂತ್ರೋಪಕರಣ ಘಟಕ',
      passwordLabel: 'ಪಾಸ್‌ವರ್ಡ್',
      confirmPasswordLabel: 'ಪಾಸ್‌ವರ್ಡ್ ದೃಢೀಕರಿಸಿ',
      termsLabel: 'ಕಾರ್ಯಕ್ಷೇತ್ರ ಪೂರ್ವವೀಕ್ಷಣೆ ನಿಯಮಗಳು ಮತ್ತು ಡೇಟಾ ಸೂಚನೆಯನ್ನು ನಾನು ಒಪ್ಪುತ್ತೇನೆ.',
      showPassword: 'ಪಾಸ್‌ವರ್ಡ್ ತೋರಿಸಿ',
      hidePassword: 'ಪಾಸ್‌ವರ್ಡ್ ಮರೆಮಾಡಿ',
      signInBtn: 'ಸೈನ್ ಇನ್',
      createAccountBtn: 'ಖಾತೆ ರಚಿಸಿ',
      sendResetBtn: 'ಮರುಹೊಂದಿಸುವ ಸೂಚನೆ ಕಳುಹಿಸಿ',
      forgotLink: 'ಪಾಸ್‌ವರ್ಡ್ ಮರೆತಿರುವಿರಾ?',
      noAccountLink: 'ಖಾತೆ ಇಲ್ಲವೇ? ಸೈನ್ ಅಪ್ ಮಾಡಿ',
      haveAccountLink: 'ಈಗಾಗಲೇ ಖಾತೆ ಇದೆಯೇ? ಸೈನ್ ಇನ್ ಮಾಡಿ',
      backToLogin: 'ಸೈನ್ ಇನ್‌ಗೆ ಹಿಂತಿರುಗಿ',
      frontendOnlyNote:
        'ಇದು ಫ್ರಂಟ್‌ಎಂಡ್ ಫಾರ್ಮ್ ಪೂರ್ವವೀಕ್ಷಣೆ ಮಾತ್ರ. ನೈಜ ದೃಢೀಕರಣವನ್ನು ಬ್ಯಾಕ್‌ಎಂಡ್ ಏಕೀಕರಣದಲ್ಲಿ ಸಂಪರ್ಕಿಸಲಾಗುತ್ತದೆ.',
      validationEmail: 'ದಯವಿಟ್ಟು ಮಾನ್ಯವಾದ ಇಮೇಲ್ ವಿಳಾಸವನ್ನು ನಮೂದಿಸಿ.',
      validationCompany: 'ದಯವಿಟ್ಟು ನಿಮ್ಮ ಕಂಪನಿ ಅಥವಾ ಘಟಕದ ಹೆಸರನ್ನು ನಮೂದಿಸಿ.',
      validationPasswordLength: 'ಪಾಸ್‌ವರ್ಡ್ ಕನಿಷ್ಠ 8 ಅಕ್ಷರಗಳನ್ನು ಹೊಂದಿರಬೇಕು.',
      validationPasswordMismatch: 'ಪಾಸ್‌ವರ್ಡ್‌ಗಳು ಹೊಂದಿಕೆಯಾಗುತ್ತಿಲ್ಲ.',
      validationTerms: 'ಖಾತೆ ರಚಿಸುವ ಮೊದಲು ದಯವಿಟ್ಟು ನಿಯಮಗಳನ್ನು ಒಪ್ಪಿಕೊಳ್ಳಿ.',
      loginSuccess: 'ಸ್ಥಳೀಯವಾಗಿ ಸೈನ್ ಇನ್ ಆಗಿದೆ. ಕಾರ್ಯಕ್ಷೇತ್ರಕ್ಕೆ ಕರೆದೊಯ್ಯಲಾಗುತ್ತಿದೆ...',
      signupSuccess: 'ಖಾತೆ ಫಾರ್ಮ್ ಪರಿಶೀಲಿಸಲಾಗಿದೆ. ಕಾರ್ಯಕ್ಷೇತ್ರಕ್ಕೆ ಕರೆದೊಯ್ಯಲಾಗುತ್ತಿದೆ...',
      resetSuccess: 'ಈ ಇಮೇಲ್ ನೋಂದಾಯಿತವಾಗಿದ್ದರೆ, ಬ್ಯಾಕ್‌ಎಂಡ್ ಮರುಹೊಂದಿಸುವ ಸೂಚನೆಗಳನ್ನು ಕಳುಹಿಸುತ್ತದೆ.',
    },
    dashboard: {
      title: 'ಪರಿಶೀಲನಾ ಕಾರ್ಯಕ್ಷೇತ್ರ',
      subtitle: 'Capture physical parts and check them against their DXF or JSON drawing.',
      primaryAction: 'ಭಾಗ ಪರಿಶೀಲಿಸಿ',
      nextStepTitle: 'ಮುಂದಿನ ಹಂತ',
      nextStepBody:
        'Capture or upload a photograph of the part, optionally with its DXF or JSON drawing. Without a drawing the result is DETECTION ONLY.',
      emptyTitle: 'ಯಾವುದೇ ಪರಿಶೀಲನಾ ದಾಖಲೆಗಳಿಲ್ಲ',
      emptyBody:
        'ಬ್ಯಾಕ್‌ಎಂಡ್ ಸಂಪರ್ಕಗೊಂಡ ನಂತರ ಅಥವಾ ಉದಾಹರಣೆ ಫಲಿತಾಂಶ ಲೋಡ್ ಆದ ನಂತರ ದಾಖಲೆಗಳು ಇತಿಹಾಸ ಮತ್ತು ವರದಿಗಳಲ್ಲಿ ಕಾಣಿಸುತ್ತವೆ.',
      referencePreviewTitle: 'ಉಲ್ಲೇಖ ಪ್ರದರ್ಶನ ಮಾದರಿ',
      referencePreviewCaption: 'ವೃತ್ತಾಕಾರದ ಯಂತ್ರೀಕೃತ ಹೌಸಿಂಗ್ · 19 ಹೊರ ರಂಧ್ರಗಳು · 3 ಪಾಕೆಟ್ ರಂಧ್ರಗಳು · ಕೇಂದ್ರ ರಂಧ್ರ',
      viewHistoryLink: 'ಇತಿಹಾಸ ಮತ್ತು ವರದಿಗಳನ್ನು ತೆರೆಯಿರಿ',
    },
    inspection: {
      pageHeading: 'ಪರಿಶೀಲನೆ ಪ್ರಾರಂಭಿಸಿ',
      pageSupport:
        'Capture or upload your part image directly above, or scroll down to choose its DXF or JSON drawing (STEP is not supported yet).',
      stage1Indicator: '1. STEP ಮಾದರಿ ಅಪ್‌ಲೋಡ್',
      stage2Indicator: '2. ಭಾಗದ ಚಿತ್ರ ಸೆರೆಹಿಡಿಯಿರಿ',
      stage3Indicator: '3. ಪರಿಶೀಲನಾ ಪ್ರಕ್ರಿಯೆ',
      stage1Heading: 'STEP ಮಾದರಿ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
      stage1DropPrompt: 'ನಿಮ್ಮ STEP/STP ಫೈಲ್ ಅನ್ನು ಇಲ್ಲಿ ಎಳೆಯಿರಿ ಅಥವಾ ಸಾಧನದಿಂದ ಆಯ್ಕೆಮಾಡಿ.',
      stage1ChooseFile: 'STEP ಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ',
      stage1SampleBtn: 'ಮಾದರಿ .STEP ಲೋಡ್ ಮಾಡಿ',
      stage1FormatNote: 'ಅಂಗೀಕೃತ ಫಾರ್ಮ್ಯಾಟ್‌ಗಳು: .step, .stp ಮಾತ್ರ (ಗರಿಷ್ಠ 100 MB)',
      stage1UnlockNotice: 'ಭಾಗದ ಚಿತ್ರ ಸೆರೆಹಿಡಿಯುವಿಕೆಯನ್ನು ತೆರೆಯಲು ಮೊದಲು .step ಅಥವಾ .stp ಫೈಲ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.',
      stage1UnlockQuickBtn: 'ಮಾದರಿ .STEP ಲೋಡ್ ಮಾಡಿ ಮತ್ತು ಮುಂದುವರಿಯಿರಿ',
      stage1SelectedLabel: 'ಆಯ್ಕೆಮಾಡಿದ ಫೈಲ್',
      stage1SizeLabel: 'ಫೈಲ್ ಗಾತ್ರ',
      stage1UploadBtn: 'ಉಲ್ಲೇಖ ಮಾದರಿ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
      stage1ReplaceBtn: 'ಫೈಲ್ ಬದಲಾಯಿಸಿ',
      stage1RemoveBtn: 'ತೆಗೆದುಹಾಕಿ',
      stage1CancelBtn: 'ಅಪ್‌ಲೋಡ್ ರದ್ದುಗೊಳಿಸಿ',
      stage1UploadingMock: 'STEP ಮಾದರಿ ಅಪ್‌ಲೋಡ್ ಅನುಕರಿಸಲಾಗುತ್ತಿದೆ (ಮಾಕ್ ಅಡಾಪ್ಟರ್)...',
      stage1SuccessMessage: 'STEP ಮಾದರಿ ಯಶಸ್ವಿಯಾಗಿ ಅಪ್‌ಲೋಡ್ ಆಗಿದೆ. ಈಗ ನೀವು ಭಾಗದ ಚಿತ್ರವನ್ನು ಸೆರೆಹಿಡಿಯಬಹುದು.',
      stage1ErrorDxf:
        'ಈ ಕಾರ್ಯವಿಧಾನದಲ್ಲಿ DXF ಫೈಲ್‌ಗಳನ್ನು ಸ್ವೀಕರಿಸಲಾಗುವುದಿಲ್ಲ. ದಯವಿಟ್ಟು .step ಅಥವಾ .stp ಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ.',
      stage1ErrorFormat: 'ಬೆಂಬಲಿತವಲ್ಲದ ಫೈಲ್ ಫಾರ್ಮ್ಯಾಟ್. .step ಮತ್ತು .stp ಮಾತ್ರ ಸ್ವೀಕರಿಸಲಾಗುತ್ತದೆ.',
      stage1ErrorEmpty: 'The selected file is empty (0 bytes). Please choose a valid DXF or JSON drawing.',
      stage1ErrorTooLarge: 'ಆಯ್ಕೆಮಾಡಿದ ಫೈಲ್ 100 MB ಮಿತಿಯನ್ನು ಮೀರಿದೆ.',
      stage1ErrorGeneric: 'ಅಪ್‌ಲೋಡ್ ಪೂರ್ಣಗೊಳಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
      stepReadyBadge: 'STEP ಮಾದರಿ ಸಿದ್ಧವಾಗಿದೆ',
      stepMissingBadge: 'ಮಾಡ್ಯೂಲ್‌ಗೆ STEP ಮಾದರಿ ಲಭ್ಯವಿದ್ದರೆ ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಬಳಸಲಾಗುತ್ತದೆ',
      stepScrollBtn: 'ಕೆಳಗೆ STEP ಮಾದರಿ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
      stepNeededAfterCapture: 'ಭಾಗದ ಚಿತ್ರ ಪರಿಶೀಲನೆಗೆ ಸಿದ್ಧವಾಗಿದೆ.',
      stage1ConditionalNote: 'ಈ ಮಾಡ್ಯೂಲ್‌ಗೆ ಇನ್ನೂ ಯಾವುದೇ STEP ಮಾದರಿ ಇಲ್ಲದಿದ್ದರೆ, ಕೆಳಗೆ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.',
      quickCaptureHeading: 'ಕ್ಯಾಮೆರಾ ಸೆರೆಹಿಡಿಯುವಿಕೆ',
      quickCaptureSupport:
        'ನೇರ ಆಟೋ-ಕ್ಯಾಪ್ಚರ್‌ಗಾಗಿ ಕ್ಯಾಮೆರಾ ಆನ್ ಮಾಡಿ ಅಥವಾ JPG/PNG ಫೋಟೋ ಆಯ್ಕೆಮಾಡಲು ಚಿತ್ರ ಅಪ್‌ಲೋಡ್ ಒತ್ತಿರಿ.',
      autoCaptureLabel: 'ಆಟೋ-ಕ್ಯಾಪ್ಚರ್',
      autoCaptureCountdown: 'ಸ್ವಯಂ ಸೆರೆಹಿಡಿಯುವಿಕೆ',
      stage2Heading: 'ಭಾಗದ ಚಿತ್ರವನ್ನು ಸೆರೆಹಿಡಿಯಿರಿ',
      stage2Support:
        'ಭಾಗವನ್ನು ಸರಿಯಾಗಿ ಇರಿಸಿ ಸ್ಪಷ್ಟ ಚಿತ್ರವನ್ನು ತೆಗೆದುಕೊಳ್ಳಿ ಅಥವಾ ಅಸ್ತಿತ್ವದಲ್ಲಿರುವ ಫೋಟೋವನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.',
      methodCapture: 'ಚಿತ್ರ ಸೆರೆಹಿಡಿಯಿರಿ',
      methodUpload: 'ಚಿತ್ರ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
      cameraStartBtn: 'ಕ್ಯಾಮೆರಾ ಸಕ್ರಿಯಗೊಳಿಸಿ',
      cameraCaptureBtn: 'ಫೋಟೋ ತೆಗೆಯಿರಿ',
      cameraWarmingBtn: 'ಕ್ಯಾಮೆರಾ ಸಿದ್ಧವಾಗುತ್ತಿದೆ...',
      cameraStopBtn: 'ಕ್ಯಾಮೆರಾ ನಿಲ್ಲಿಸಿ',
      cameraRetryBtn: 'ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ',
      cameraPermissionDenied:
        'ಬ್ರೌಸರ್ ಕ್ಯಾಮೆರಾ ಅನುಮತಿಯನ್ನು ನಿರಾಕರಿಸಿದೆ. ಅನುಮತಿ ನೀಡಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ ಅಥವಾ ಕೆಳಗೆ ಚಿತ್ರ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.',
      cameraUnavailable:
        'ಈ ಸಾಧನದಲ್ಲಿ ಕ್ಯಾಮೆರಾ ಲಭ್ಯವಿಲ್ಲ. ಬದಲಾಗಿ JPG ಅಥವಾ PNG ಫೋಟೋವನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಅಥವಾ ಮಾದರಿ ಫೋಟೋ ಬಳಸಿ.',
      cameraBusy:
        'ಕ್ಯಾಮೆರಾ ಪ್ರಸ್ತುತ ಬೇರೆ ಅಪ್ಲಿಕೇಶನ್‌ನಲ್ಲಿ ಬಳಕೆಯಲ್ಲಿದೆ. ಅದನ್ನು ಮುಚ್ಚಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ ಅಥವಾ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.',
      cameraInsecureContext:
        'ಲೈವ್ ಕ್ಯಾಮೆರಾ ಬಳಸಲು HTTPS ಅಥವಾ localhost (ಸುರಕ್ಷಿತ ಸಂದರ್ಭ) ಅಗತ್ಯವಿದೆ. ಕೆಳಗೆ ಚಿತ್ರ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.',
      cameraIdleHelp:
        'ಲೈವ್ ಚಿತ್ರೀಕರಣಕ್ಕಾಗಿ ಕ್ಯಾಮೆರಾ ಆನ್ ಮಾಡಿ ಅಥವಾ JPG/JPEG/PNG ಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ.',
      uploadImageBtn: 'ಚಿತ್ರ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
      uploadImageQuickBtn: 'ಚಿತ್ರ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
      useSampleImageBtn: 'ಮಾದರಿ ಭಾಗದ ಫೋಟೋ ಸೆರೆಹಿಡಿಯಿರಿ (DEMO)',
      imageFormatNote: 'ಬೆಂಬಲಿತ ಚಿತ್ರ ಫಾರ್ಮ್ಯಾಟ್‌ಗಳು: JPG, JPEG, PNG (ಗರಿಷ್ಠ 25 MB)',
      imageRetakeBtn: 'ಮತ್ತೆ ಸೆರೆಹಿಡಿಯಿರಿ',
      imageReplaceBtn: 'ಚಿತ್ರ ಬದಲಾಯಿಸಿ',
      imageRemoveBtn: 'ಚಿತ್ರ ತೆಗೆದುಹಾಕಿ',
      imageErrorFormat: 'ಬೆಂಬಲಿತವಲ್ಲದ ಚಿತ್ರ ಫಾರ್ಮ್ಯಾಟ್. JPG, JPEG ಅಥವಾ PNG ಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ.',
      zoomInLabel: 'ಜೂಮ್ ಇನ್',
      zoomOutLabel: 'ಜೂಮ್ ಔಟ್',
      zoomResetLabel: 'ಮರುಹೊಂದಿಸಿ',
      backToStepBtn: 'STEP ಫೈಲ್ ಬದಲಾಯಿಸಿ',
      continueBtn: 'ಪರಿಶೀಲನೆಗೆ ಮುಂದುವರಿಯಿರಿ',
      stage3Heading: 'ಪರಿಶೀಲನಾ ಹಸ್ತಾಂತರ',
      stage3Processing: 'ಪರಿಶೀಲನಾ ಪ್ಯಾಕೇಜ್ ಸಿದ್ಧಪಡಿಸಲಾಗುತ್ತಿದೆ (ಮಾಕ್ ಅಡಾಪ್ಟರ್)...',
      stage3AwaitingTitle: 'ಬ್ಯಾಕ್‌ಎಂಡ್ ಪರಿಶೀಲನೆಗೆ ಸಿದ್ಧವಾಗಿದೆ',
      stage3AwaitingBody:
        'STEP ಉಲ್ಲೇಖ ಮಾದರಿ ಮತ್ತು ಭಾಗದ ಚಿತ್ರ ಎರಡೂ ಪರಿಶೀಲಿಸಲ್ಪಟ್ಟಿವೆ. ನೈಜ ಅಳತೆಗಳಿಗಾಗಿ Python ಬ್ಯಾಕ್‌ಎಂಡ್ ಸಂಪರ್ಕ ಅಗತ್ಯವಿದೆ.',
      stage3LoadDemoBtn: 'ಉದಾಹರಣೆ ಫಲಿತಾಂಶ ವಿನ್ಯಾಸ ನೋಡಿ (DEMO DATA)',
      stage3StartAnotherBtn: 'ಇನ್ನೊಂದು ಪರಿಶೀಲನೆ ಪ್ರಾರಂಭಿಸಿ',
      stage3BackToImageBtn: 'ಚಿತ್ರ ಸೆರೆಹಿಡಿಯುವಿಕೆಗೆ ಹಿಂತಿರುಗಿ',
    },
    results: {
      heading: 'ಪರಿಶೀಲನಾ ಫಲಿತಾಂಶಗಳು',
      demoBanner: 'DEMO DATA — UI ಪರಿಶೀಲನೆಗಾಗಿ ಉದಾಹರಣೆ ಬ್ಯಾಕ್‌ಎಂಡ್ ಫಲಿತಾಂಶ.',
      partLabel: 'ಭಾಗ',
      stepFileLabel: 'STEP ಉಲ್ಲೇಖ',
      verdictLabel: 'ಒಟ್ಟು ತೀರ್ಮಾನ',
      featuresCountLabel: 'ಪರಿಶೀಲಿಸಿದ ವೈಶಿಷ್ಟ್ಯಗಳು',
      annotatedViewTitle: 'ಟಿಪ್ಪಣಿ ಮಾಡಿದ ಭಾಗದ ನೋಟ',
      annotatedViewHint: 'ನಿರ್ದೇಶಾಂಕಗಳು ಲಭ್ಯವಿದ್ದಾಗ ಗುರುತು ತೋರಿಸಲು ಕೋಷ್ಟಕದ ಸಾಲನ್ನು ಆಯ್ಕೆಮಾಡಿ.',
      noImageAvailable: 'ಈ ಪರಿಶೀಲನೆಗೆ ಟಿಪ್ಪಣಿ ಮಾಡಿದ ಚಿತ್ರ ಲಭ್ಯವಿಲ್ಲ.',
      featureTableTitle: 'ವೈಶಿಷ್ಟ್ಯ ಅಳತೆ ವಿವರ',
      colFeature: 'ವೈಶಿಷ್ಟ್ಯ',
      colStatus: 'ಸ್ಥಿತಿ',
      colNominal: 'ನಾಮಮಾತ್ರ',
      colMeasured: 'ಅಳೆದದ್ದು',
      colDeviation: 'ವ್ಯತ್ಯಾಸ',
      colTolerance: 'ಸಹಿಷ್ಣುತೆ',
      colUncertainty: 'ಅನಿಶ್ಚಿತತೆ',
      colNotes: 'ಟಿಪ್ಪಣಿಗಳು',
      notAvailable: 'ಲಭ್ಯವಿಲ್ಲ',
      exportCsv: 'CSV ರಫ್ತು',
      exportJson: 'JSON ರಫ್ತು',
      printReport: 'ವರದಿ ಮುದ್ರಿಸಿ',
      guardBandTitle: 'ಗಾರ್ಡ್-ಬ್ಯಾಂಡ್ ಟಿಪ್ಪಣಿ',
      softWallTitle: 'ಸಾಫ್ಟ್-ವಾಲ್ ಟಿಪ್ಪಣಿ',
      cantVerifyLabel: 'ದೃಢೀಕರಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ',
      toleranceConfigTitle: 'ಬ್ಯಾಕ್‌ಎಂಡ್ ಸಹಿಷ್ಣುತೆ ಸಂರಚನೆ',
      warningsTitle: 'ಪರಿಶೀಲನಾ ಎಚ್ಚರಿಕೆಗಳು',
      clearSelection: 'ಹೈಲೈಟ್ ತೆರವುಗೊಳಿಸಿ',
    },
    history: {
      title: 'ಇತಿಹಾಸ ಮತ್ತು ವರದಿಗಳು',
      subtitle: 'ಪೂರ್ಣಗೊಂಡ ಪರಿಶೀಲನೆಗಳು, ವ್ಯತ್ಯಾಸ ವಿಶ್ಲೇಷಣೆ ಮತ್ತು ವರದಿಗಳನ್ನು ಪರಿಶೀಲಿಸಿ.',
      tabHistory: 'ಇತಿಹಾಸ',
      tabAnalysis: 'ವಿಶ್ಲೇಷಣೆ',
      tabReports: 'ವರದಿಗಳು',
      searchPlaceholder: 'ಪರಿಶೀಲನಾ ID, ಭಾಗದ ಹೆಸರು ಅಥವಾ STEP ಫೈಲ್ ಮೂಲಕ ಹುಡುಕಿ...',
      allVerdicts: 'ಎಲ್ಲಾ ತೀರ್ಮಾನಗಳು',
      dateFrom: 'ಪ್ರಾರಂಭ ದಿನಾಂಕ',
      dateTo: 'ಅಂತಿಮ ದಿನಾಂಕ',
      clearFilters: 'ಫಿಲ್ಟರ್ ತೆರವುಗೊಳಿಸಿ',
      emptyTitle: 'ಯಾವುದೇ ಪರಿಶೀಲನಾ ಇತಿಹಾಸ ಲಭ್ಯವಿಲ್ಲ',
      emptyBody:
        'ನಿಮ್ಮ ಮೊದಲ ಪರಿಶೀಲನೆಯನ್ನು ಪ್ರಾರಂಭಿಸಿ ಅಥವಾ ಕೋಷ್ಟಕ ಮತ್ತು ವಿಶ್ಲೇಷಣೆ ನೋಡಲು ಉದಾಹರಣೆ ಡೇಟಾ ಲೋಡ್ ಮಾಡಿ.',
      startFirstBtn: 'ಮೊದಲ ಪರಿಶೀಲನೆ ಪ್ರಾರಂಭಿಸಿ',
      loadDemoBtn: 'ಉದಾಹರಣೆ ದಾಖಲೆ ಲೋಡ್ ಮಾಡಿ (DEMO DATA)',
      clearDemoBtn: 'ಡೆಮೋ ದಾಖಲೆಗಳನ್ನು ತೆರವುಗೊಳಿಸಿ',
      openDetailsBtn: 'ವಿವರಗಳನ್ನು ತೆರೆಯಿರಿ',
      analysisEmptyTitle: 'ವಿಶ್ಲೇಷಣೆಗಾಗಿ ಪರಿಶೀಲನಾ ದಾಖಲೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ',
      analysisEmptyBody: 'ಅಳತೆ ಡೇಟಾ ಲಭ್ಯವಿದ್ದಾಗ ಮಾತ್ರ ವ್ಯತ್ಯಾಸ ಚಾರ್ಟ್ ಕಾಣಿಸುತ್ತದೆ.',
      analysisChartTitle: 'ವೈಶಿಷ್ಟ್ಯ ವ್ಯತ್ಯಾಸ vs ಸಹಿಷ್ಣುತೆ (mm)',
      reportsEmptyTitle: 'ಯಾವುದೇ ವರದಿಗಳಿಲ್ಲ',
      reportsEmptyBody: 'ಪರಿಶೀಲನಾ ಫಲಿತಾಂಶ ಲಭ್ಯವಿದ್ದಾಗ CSV ಮತ್ತು JSON ರಫ್ತು ಸಕ್ರಿಯವಾಗುತ್ತದೆ.',
    },
    settings: {
      title: 'ಸೆಟ್ಟಿಂಗ್‌ಗಳು',
      subtitle: 'ಭಾಷೆ, ಆಪರೇಟರ್ ಪ್ರದರ್ಶನ ಆದ್ಯತೆಗಳು ಮತ್ತು ಡೆಮೋ ಡೇಟಾವನ್ನು ನಿರ್ವಹಿಸಿ.',
      languageSectionTitle: 'ಇಂಟರ್ಫೇಸ್ ಭಾಷೆ',
      languageSectionDesc: 'ಅಪ್ಲಿಕೇಶನ್ ಭಾಷೆಯನ್ನು ಇಂಗ್ಲಿಷ್, ಕನ್ನಡ ಅಥವಾ ಹಿಂದಿಗೆ ಬದಲಾಯಿಸಿ.',
      languageLabel: 'ಪ್ರದರ್ಶನ ಭಾಷೆ',
      profileSectionTitle: 'ಆಪರೇಟರ್ ಆದ್ಯತೆಗಳು',
      operatorNameLabel: 'ಆಪರೇಟರ್ ಹೆಸರು (ಸ್ಥಳೀಯ ಪ್ರದರ್ಶನ)',
      stationLabel: 'ಪರಿಶೀಲನಾ ಕೇಂದ್ರದ ಹೆಸರು',
      unitsLabel: 'ಅಳತೆ ಘಟಕಗಳು',
      reducedMotionLabel: '3D ಚಲನೆ ಮತ್ತು ಸ್ಕ್ರಾಲ್ ಅನಿಮೇಷನ್ ಕಡಿಮೆ ಮಾಡಿ',
      saveBtn: 'ಆದ್ಯತೆಗಳನ್ನು ಉಳಿಸಿ',
      savedMessage: 'ಆದ್ಯತೆಗಳನ್ನು ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಸ್ಥಳೀಯವಾಗಿ ಉಳಿಸಲಾಗಿದೆ.',
      demoSectionTitle: 'ಉದಾಹರಣೆ ಡೇಟಾ ನಿಯಂತ್ರಣ',
      demoSectionDesc: 'ಇತಿಹಾಸ ಮತ್ತು ವರದಿಗಳಿಂದ ಸ್ಥಳೀಯವಾಗಿ ಲೋಡ್ ಮಾಡಿದ ಡೆಮೋ ದಾಖಲೆಗಳನ್ನು ತೆರವುಗೊಳಿಸಿ.',
    },
    statuses: {
      OK: 'ಸರಿ (OK)',
      DETECTED: 'ಪತ್ತೆಯಾಗಿದೆ',
      DEVIATES: 'ವ್ಯತ್ಯಾಸವಿದೆ',
      MISSING: 'ಕಾಣೆಯಾಗಿದೆ',
      'NOT MEASURED': 'ಅಳೆದಿಲ್ಲ',
      UNKNOWN: 'ತಿಳಿದಿಲ್ಲ (UNKNOWN)',
    },
    verdicts: {
      PASS: 'PASS',
      REJECT: 'REJECT',
      NEEDS_REVIEW: 'NEEDS REVIEW',
      DETECTION_ONLY: 'DETECTION ONLY',
      NOT_EVALUATED: 'NOT EVALUATED',
    },
  },
  hi: {
    brandName: 'PRODUCT QUALITY CHECK',
    tagline: 'जांचें। मापें। गुणवत्ता सत्यापित करें।',
    nav: {
      home: 'होम',
      features: 'विशेषताएं',
      howItWorks: 'यह कैसे काम करता है',
      technology: 'तकनीक',
      about: 'परिचय',
      login: 'लॉगिन',
      homePage: 'होम पेज',
      dashboard: 'डैशबोर्ड',
      newInspection: 'पुर्जा जांचें',
      historyReports: 'इतिहास और रिपोर्ट',
      settings: 'सेटिंग्स',
    },
    publicSite: {
      heroHeading: 'जानें कि आपके पुर्जे आवश्यकताओं को पूरा करते हैं या नहीं।',
      heroSupport:
        'Use a DXF or JSON drawing as the reference, capture the physical part and review the inspection results in one place.',
      startInspection: 'निरीक्षण शुरू करें',
      heroViewportCaption:
        'मशीनीकृत गोलाकार हाउसिंग ज्यामिति पर आधारित इंटरैक्टिव 3D प्रदर्शन',
      modelFootnote:
        'दृश्यमान हाउसिंग विशेषताओं पर आधारित उदाहरणात्मक 3D मॉडल। यह आयाम-सत्यापित CAD मॉडल नहीं है।',
      featuresHeading: 'उत्पादन गुणवत्ता टीमों के लिए निर्मित',
      featuresSubtitle:
        '3D संदर्भ ज्यामिति को भौतिक पुर्जे की इमेजिंग से जोड़ने वाला स्पष्ट कार्यप्रवाह।',
      feature1Title: 'STEP संदर्भ अपलोड',
      feature1Body:
        'पुर्जे की तस्वीर लेने से पहले .step या .stp संदर्भ मॉडल अपलोड करें। सख्त फ़ाइल सत्यापन असमर्थित प्रारूपों को रोकता है।',
      feature2Title: 'निर्देशित पुर्जा छवि कैप्चर',
      feature2Body:
        'जुड़े हुए कैमरे से सीधे पुर्जे की तस्वीर कैप्चर करें या डिवाइस से JPG या PNG फ़ोटो चुनें, स्पष्ट अनुमति और फ़ॉलबैक स्थितियों के साथ।',
      feature3Title: 'फ़ीचर-स्तरीय स्थिति और टॉलरेंस',
      feature3Body:
        'नाममात्र आयाम, मापे गए मान, विचलन और टॉलरेंस की तुलना टेक्स्ट लेबल और आइकन के साथ करें।',
      feature4Title: 'एकीकृत इतिहास और रिपोर्ट',
      feature4Body:
        'पिछले निरीक्षण रिकॉर्ड, विचलन चार्ट और एनोटेटेड चित्र एक ही स्क्रीन में देखें तथा सत्यापित डेटा उपलब्ध होने पर CSV और JSON रिपोर्ट निर्यात करें।',
      howItWorksHeading: 'यह कैसे काम करता है',
      howItWorksSubtitle: '3D संदर्भ मॉडल से सत्यापित निरीक्षण रिपोर्ट तक चार चरण।',
      step1Title: '01. STEP मॉडल अपलोड करें',
      step1Body:
        'अपना .step या .stp मॉडल चुनें और सत्यापित करें। सफल अपलोड के बाद ही अगला चरण सक्रिय होता है।',
      step2Title: '02. पुर्जे की छवि कैप्चर करें',
      step2Body:
        'पुर्जे को सही स्थिति में रखें और स्पष्ट फ़ोटो लें, या मौजूदा JPG/PNG छवि अपलोड करें।',
      step3Title: '03. निरीक्षण प्रक्रिया',
      step3Body:
        'निरीक्षण सेवा भौतिक छवि को STEP ज्यामिति के साथ संरेखित करती है और बोर तथा छेदों का मूल्यांकन करती है।',
      step4Title: '04. परिणाम और रिपोर्ट देखें',
      step4Body:
        'मिलान, विचलित या अनुपस्थित विशेषताओं को एनोटेटेड छवि के साथ देखें और CSV या JSON रिपोर्ट निर्यात करें।',
      explodedHeading: 'घटक परत विश्लेषण',
      explodedSubtitle:
        'मशीनीकृत हाउसिंग संरचना और उदाहरणात्मक असेंबली परतों को देखने के लिए स्क्रॉल या स्लाइड करें।',
      explodedDisclaimer:
        'बाहरी फ्लैंज ज्यामिति संदर्भ फ़ोटो पर आधारित है; आंतरिक स्पेसर, सील और फास्टनर परतें उदाहरणात्मक हैं।',
      explodedSliderLabel: 'असेंबली पृथक्करण',
      explodedAssembled: 'संयोजित',
      explodedSeparated: 'विस्तारित',
      alignmentHeading: 'STEP मॉडल संरेखण',
      alignmentSubtitle:
        'यह दर्शाने वाला उदाहरण कि 3D STEP संदर्भ कैप्चर किए गए पुर्जे से कैसे मेल खाता है।',
      alignmentBody:
        'प्रत्येक बोर और परिधीय छेद को मापने से पहले, पाइपलाइन ओरिएंटेशन, स्केल और परिप्रेक्ष्य को STEP मॉडल के साथ संरेखित करती है। यह केवल एक उदाहरणात्मक दृश्य है।',
      alignmentBadge: 'उदाहरणात्मक कार्यप्रवाह प्रदर्शन',
      scanningHeading: 'फ़ीचर स्कैनिंग अनुक्रम',
      scanningSubtitle:
        'केंद्रीय बोर, 19 परिधीय रिम छेद, 3 आंतरिक पॉकेट छेद और रिम नॉच का सत्यापन।',
      scanningBody:
        'स्कैन स्वीप गोलाकार हाउसिंग मॉडल की वास्तविक ज्यामितीय स्थितियों पर प्रत्येक मशीनीकृत उद्घाटन को चिह्नित करता है।',
      scanToggle: 'स्कैन पूर्वावलोकन शुरू करें',
      scanPause: 'स्कैन रोकें',
      techHeading: 'निरीक्षण पद्धति',
      techSubtitle: 'पारदर्शी और इंजीनियर-सत्यापन योग्य मेट्रोलॉजी के लिए डिज़ाइन किया गया।',
      techBody1:
        'प्रत्येक माप नाममात्र मूल्य, मापा गया मान, विचलन और स्पष्ट स्थिति (OK, DETECTED, DEVIATES, MISSING, या NOT MEASURED) प्रदर्शित करता है।',
      techBody2:
        'फ्रंटएंड टाइप्ड सर्विस एडॉप्टर के माध्यम से Python बैकएंड एकीकरण के लिए तैयार है।',
      aboutHeading: 'उद्देश्य और उपयोगकर्ता',
      aboutBody:
        'PRODUCT QUALITY CHECK हार्डवेयर निर्माताओं, उत्पादन इंजीनियरों और गुणवत्ता-नियंत्रण निरीक्षकों के लिए बनाया गया है।',
      footerNote:
        'PRODUCT QUALITY CHECK — स्वतंत्र फ्रंटएंड प्रोटोटाइप। बैकएंड एकीकरण लंबित है।',
      openWorkspace: 'निरीक्षण कार्यक्षेत्र खोलें',
      moreLabel: 'अधिक',
      lessLabel: 'कम',
      autoPlayLabel: 'ऑटो-प्ले',
      pauseLabel: 'रोकें',
    },
    auth: {
      loginTitle: 'निरीक्षण कार्यक्षेत्र में साइन इन करें',
      loginSubtitle: 'गुणवत्ता कार्यक्षेत्र तक पहुंचने के लिए अपना विवरण दर्ज करें।',
      signupTitle: 'ऑपरेटर खाता बनाएं',
      signupSubtitle: 'फ्रंटएंड पूर्वावलोकन के लिए स्थानीय प्रोफ़ाइल सेट करें।',
      forgotTitle: 'पासवर्ड रीसेट करें',
      forgotSubtitle: 'पासवर्ड रीसेट प्रक्रिया देखने के लिए अपना कार्य ईमेल दर्ज करें।',
      emailLabel: 'कार्य ईमेल',
      companyLabel: 'कंपनी / संयंत्र का नाम',
      companyPlaceholder: 'प्रिसिजन मशीनिंग प्रा. लि.',
      passwordLabel: 'पासवर्ड',
      confirmPasswordLabel: 'पासवर्ड की पुष्टि करें',
      termsLabel: 'मैं कार्यक्षेत्र पूर्वावलोकन शर्तों और डेटा-प्रबंधन सूचना को स्वीकार करता/करती हूँ।',
      showPassword: 'पासवर्ड दिखाएं',
      hidePassword: 'पासवर्ड छिपाएं',
      signInBtn: 'साइन इन करें',
      createAccountBtn: 'खाता बनाएं',
      sendResetBtn: 'रीसेट निर्देश भेजें',
      forgotLink: 'पासवर्ड भूल गए?',
      noAccountLink: 'खाता नहीं है? साइन अप करें',
      haveAccountLink: 'पहले से खाता है? साइन इन करें',
      backToLogin: 'साइन इन पर वापस जाएं',
      frontendOnlyNote:
        'यह केवल फ्रंटएंड फ़ॉर्म पूर्वावलोकन है। वास्तविक प्रमाणीकरण बैकएंड एकीकरण के समय जोड़ा जाएगा।',
      validationEmail: 'कृपया एक मान्य कार्य ईमेल पता दर्ज करें।',
      validationCompany: 'कृपया अपनी कंपनी या संयंत्र का नाम दर्ज करें।',
      validationPasswordLength: 'पासवर्ड कम से कम 8 वर्णों का होना चाहिए।',
      validationPasswordMismatch: 'पासवर्ड मेल नहीं खाते।',
      validationTerms: 'खाता बनाने से पहले कृपया शर्तें स्वीकार करें।',
      loginSuccess: 'स्थानीय रूप से साइन इन हो गया। कार्यक्षेत्र पर जा रहे हैं...',
      signupSuccess: 'खाता फ़ॉर्म सत्यापित हो गया। कार्यक्षेत्र पर जा रहे हैं...',
      resetSuccess: 'यदि यह ईमेल पंजीकृत है, तो बैकएंड रीसेट निर्देश भेजेगा।',
    },
    dashboard: {
      title: 'निरीक्षण कार्यक्षेत्र',
      subtitle: 'Capture physical parts and check them against their DXF or JSON drawing.',
      primaryAction: 'पुर्जा जांचें',
      nextStepTitle: 'अगला चरण',
      nextStepBody:
        'Capture or upload a photograph of the part, optionally with its DXF or JSON drawing. Without a drawing the result is DETECTION ONLY.',
      emptyTitle: 'कोई निरीक्षण रिकॉर्ड लोड नहीं है',
      emptyBody:
        'बैकएंड जुड़ने या नमूना परिणाम लोड करने के बाद पूर्ण निरीक्षण इतिहास और रिपोर्ट में दिखाई देंगे।',
      referencePreviewTitle: 'संदर्भ प्रदर्शन मॉडल',
      referencePreviewCaption: 'गोलाकार मशीनीकृत हाउसिंग · 19 परिधीय छेद · 3 पॉकेट छेद · केंद्रीय बोर',
      viewHistoryLink: 'इतिहास और रिपोर्ट खोलें',
    },
    inspection: {
      pageHeading: 'निरीक्षण शुरू करें',
      pageSupport:
        'Capture or upload your part image directly above, or scroll down to choose its DXF or JSON drawing (STEP is not supported yet).',
      stage1Indicator: '1. STEP मॉडल अपलोड',
      stage2Indicator: '2. पुर्जे की छवि कैप्चर',
      stage3Indicator: '3. निरीक्षण प्रक्रिया',
      stage1Heading: 'STEP मॉडल अपलोड करें',
      stage1DropPrompt: 'अपनी STEP/STP फ़ाइल यहां खींचें और छोड़ें, या डिवाइस से चुनें।',
      stage1ChooseFile: 'STEP फ़ाइल चुनें',
      stage1SampleBtn: 'नमूना .STEP लोड करें',
      stage1FormatNote: 'स्वीकृत प्रारूप: केवल .step, .stp (अधिकतम 100 MB)',
      stage1UnlockNotice: 'पुर्जे की छवि कैप्चर खोलने के लिए पहले नीचे .step या .stp मॉडल अपलोड करें।',
      stage1UnlockQuickBtn: 'नमूना .STEP लोड करें और कैप्चर खोलें',
      stage1SelectedLabel: 'चयनित फ़ाइल',
      stage1SizeLabel: 'फ़ाइल आकार',
      stage1UploadBtn: 'संदर्भ मॉडल अपलोड करें',
      stage1ReplaceBtn: 'फ़ाइल बदलें',
      stage1RemoveBtn: 'हटाएं',
      stage1CancelBtn: 'अपलोड रद्द करें',
      stage1UploadingMock: 'STEP संदर्भ अपलोड का अनुकरण हो रहा है (मॉक एडॉप्टर)...',
      stage1SuccessMessage: 'STEP मॉडल सफलतापूर्वक अपलोड हो गया। अब आप पुर्जे की छवि कैप्चर कर सकते हैं।',
      stage1ErrorDxf:
        'इस कार्यप्रवाह में DXF फ़ाइलें स्वीकार नहीं की जाती हैं। कृपया .step या .stp फ़ाइल चुनें।',
      stage1ErrorFormat: 'असमर्थित फ़ाइल प्रारूप। केवल .step और .stp मॉडल स्वीकार किए जाते हैं।',
      stage1ErrorEmpty: 'The selected file is empty (0 bytes). Please choose a valid DXF or JSON drawing.',
      stage1ErrorTooLarge: 'चयनित फ़ाइल 100 MB सीमा से अधिक है।',
      stage1ErrorGeneric: 'अपलोड पूरा नहीं हो सका। कृपया पुनः प्रयास करें।',
      stepReadyBadge: 'STEP मॉडल तैयार है',
      stepMissingBadge: 'मॉड्यूल के लिए उपलब्ध होने पर बैकग्राउंड STEP स्वचालित उपयोग होगा',
      stepScrollBtn: 'नीचे STEP मॉडल अपलोड करें',
      stepNeededAfterCapture: 'पुर्जे की छवि निरीक्षण के लिए तैयार है।',
      stage1ConditionalNote: 'यदि इस मॉड्यूल के लिए पहले से कोई STEP मॉडल मौजूद नहीं है, तो नीचे अपलोड करें।',
      quickCaptureHeading: 'कैमरा कैप्चर',
      quickCaptureSupport:
        'डायरेक्ट ऑटो-कैप्चर के लिए कैमरा सक्षम करें या JPG/PNG फ़ाइल चुनने के लिए छवि अपलोड पर क्लिक करें।',
      autoCaptureLabel: 'ऑटो-कैप्चर',
      autoCaptureCountdown: 'ऑटो-कैप्चर हो रहा है',
      stage2Heading: 'पुर्जे की छवि कैप्चर करें',
      stage2Support:
        'पुर्जे को सही स्थिति में रखें और स्पष्ट छवि कैप्चर करें, या मौजूदा फ़ोटो अपलोड करें।',
      methodCapture: 'छवि कैप्चर करें',
      methodUpload: 'छवि अपलोड करें',
      cameraStartBtn: 'कैमरा सक्षम करें',
      cameraCaptureBtn: 'फ़ोटो कैप्चर करें',
      cameraWarmingBtn: 'कैमरा तैयार हो रहा है...',
      cameraStopBtn: 'कैमरा बंद करें',
      cameraRetryBtn: 'कैमरा पुनः प्रयास करें',
      cameraPermissionDenied:
        'ब्राउज़र द्वारा कैमरा अनुमति अस्वीकार कर दी गई। अनुमति देकर पुनः प्रयास करें या नीचे छवि अपलोड का उपयोग करें।',
      cameraUnavailable:
        'इस डिवाइस में कोई सक्रिय कैमरा नहीं मिला। इसके बजाय JPG/PNG फ़ोटो अपलोड करें या नमूना फ़ोटो कैप्चर करें।',
      cameraBusy:
        'कैमरा वर्तमान में किसी अन्य टैब या ऐप में व्यस्त है। अन्य कैमरा स्ट्रीम बंद करके पुनः प्रयास करें या फ़ोटो अपलोड करें।',
      cameraInsecureContext:
        'लाइव कैमरा के लिए HTTPS या localhost (सुरक्षित संदर्भ) आवश्यक है। नीचे छवि अपलोड से JPG या PNG चुनें।',
      cameraIdleHelp:
        'लाइव कैप्चर के लिए कैमरा चालू करें या JPG/JPEG/PNG फ़ाइल चुनने के लिए छवि अपलोड पर जाएं।',
      uploadImageBtn: 'छवि अपलोड करें',
      uploadImageQuickBtn: 'छवि अपलोड करें',
      useSampleImageBtn: 'नमूना पुर्जा फ़ोटो कैप्चर करें (DEMO)',
      imageFormatNote: 'समर्थित छवि प्रारूप: JPG, JPEG, PNG (अधिकतम 25 MB)',
      imageRetakeBtn: 'पुनः कैप्चर करें',
      imageReplaceBtn: 'छवि बदलें',
      imageRemoveBtn: 'छवि हटाएं',
      imageErrorFormat: 'असमर्थित छवि प्रारूप। कृपया JPG, JPEG या PNG फ़ाइल चुनें।',
      zoomInLabel: 'ज़ूम इन',
      zoomOutLabel: 'ज़ूम आउट',
      zoomResetLabel: 'रीसेट',
      backToStepBtn: 'STEP फ़ाइल बदलें',
      continueBtn: 'निरीक्षण के लिए आगे बढ़ें',
      stage3Heading: 'निरीक्षण कार्यप्रवाह हैंडऑफ़',
      stage3Processing: 'निरीक्षण पैकेज तैयार किया जा रहा है (मॉक एडॉप्टर)...',
      stage3AwaitingTitle: 'बैकएंड निरीक्षण के लिए तैयार',
      stage3AwaitingBody:
        'STEP संदर्भ मॉडल और पुर्जे की छवि दोनों सत्यापित हैं। वास्तविक माप और टॉलरेंस परिणामों के लिए Python बैकएंड को जोड़ना आवश्यक है।',
      stage3LoadDemoBtn: 'नमूना परिणाम लेआउट देखें (DEMO DATA)',
      stage3StartAnotherBtn: 'एक और निरीक्षण शुरू करें',
      stage3BackToImageBtn: 'छवि कैप्चर पर वापस जाएं',
    },
    results: {
      heading: 'निरीक्षण परिणाम',
      demoBanner: 'DEMO DATA — केवल UI सत्यापन के लिए उदाहरणात्मक बैकएंड परिणाम।',
      partLabel: 'पुर्जा',
      stepFileLabel: 'STEP संदर्भ',
      verdictLabel: 'कुल निर्णय',
      featuresCountLabel: 'मूल्यांकित विशेषताएं',
      annotatedViewTitle: 'एनोटेटेड पुर्जा दृश्य',
      annotatedViewHint: 'निर्देशांक उपलब्ध होने पर मार्कर को हाइलाइट करने के लिए तालिका की पंक्ति चुनें।',
      noImageAvailable: 'इस निरीक्षण के लिए कोई एनोटेटेड छवि उपलब्ध नहीं है।',
      featureTableTitle: 'फ़ीचर माप विवरण',
      colFeature: 'विशेषता',
      colStatus: 'स्थिति',
      colNominal: 'नाममात्र',
      colMeasured: 'मापा गया',
      colDeviation: 'विचलन',
      colTolerance: 'टॉलरेंस',
      colUncertainty: 'अनिश्चितता',
      colNotes: 'टिप्पणियां',
      notAvailable: 'उपलब्ध नहीं',
      exportCsv: 'CSV निर्यात करें',
      exportJson: 'JSON निर्यात करें',
      printReport: 'रिपोर्ट प्रिंट करें',
      guardBandTitle: 'गार्ड-बैंड टिप्पणी',
      softWallTitle: 'सॉफ्ट-वॉल टिप्पणी',
      cantVerifyLabel: 'सत्यापित नहीं किया जा सकता',
      toleranceConfigTitle: 'बैकएंड टॉलरेंस कॉन्फ़िगरेशन',
      warningsTitle: 'निरीक्षण चेतावनियां',
      clearSelection: 'हाइलाइट हटाएं',
    },
    history: {
      title: 'इतिहास और रिपोर्ट',
      subtitle: 'पूर्ण निरीक्षण, फ़ीचर-स्तरीय विचलन विश्लेषण और डाउनलोड करने योग्य रिपोर्ट देखें।',
      tabHistory: 'इतिहास',
      tabAnalysis: 'विश्लेषण',
      tabReports: 'रिपोर्ट',
      searchPlaceholder: 'निरीक्षण ID, पुर्जे के नाम या STEP फ़ाइल से खोजें...',
      allVerdicts: 'सभी निर्णय',
      dateFrom: 'प्रारंभ दिनांक',
      dateTo: 'अंतिम दिनांक',
      clearFilters: 'फ़िल्टर हटाएं',
      emptyTitle: 'अभी कोई निरीक्षण इतिहास उपलब्ध नहीं है',
      emptyBody:
        'अपना पहला निरीक्षण शुरू करें या तालिका और विश्लेषण लेआउट देखने के लिए वैकल्पिक डेमो डेटा लोड करें।',
      startFirstBtn: 'पहला निरीक्षण शुरू करें',
      loadDemoBtn: 'नमूना रिकॉर्ड लोड करें (DEMO DATA)',
      clearDemoBtn: 'डेमो रिकॉर्ड हटाएं',
      openDetailsBtn: 'निरीक्षण विवरण खोलें',
      analysisEmptyTitle: 'विश्लेषण के लिए एक निरीक्षण रिकॉर्ड चुनें',
      analysisEmptyBody: 'संरचित माप डेटा उपलब्ध होने पर ही विचलन चार्ट दिखाई देता है।',
      analysisChartTitle: 'फ़ीचर विचलन बनाम टॉलरेंस (mm)',
      reportsEmptyTitle: 'अभी कोई डाउनलोड करने योग्य रिपोर्ट नहीं है',
      reportsEmptyBody: 'निरीक्षण परिणाम उपलब्ध होने पर CSV और JSON निर्यात सक्रिय हो जाता है।',
    },
    settings: {
      title: 'सेटिंग्स',
      subtitle: 'इंटरफ़ेस भाषा, ऑपरेटर स्टेशन लेबल और डेमो डेटा विकल्प प्रबंधित करें।',
      languageSectionTitle: 'इंटरफ़ेस भाषा',
      languageSectionDesc: 'पूरे एप्लिकेशन इंटरफ़ेस को अंग्रेज़ी, कन्नड़ और हिंदी के बीच बदलें।',
      languageLabel: 'प्रदर्शन भाषा',
      profileSectionTitle: 'ऑपरेटर और प्रदर्शन प्राथमिकताएं',
      operatorNameLabel: 'ऑपरेटर का नाम (स्थानीय प्रदर्शन)',
      stationLabel: 'निरीक्षण स्टेशन लेबल',
      unitsLabel: 'माप इकाइयां',
      reducedMotionLabel: '3D गति और स्क्रॉल एनीमेशन कम करें',
      saveBtn: 'प्राथमिकताएं सहेजें',
      savedMessage: 'प्राथमिकताएं ब्राउज़र में स्थानीय रूप से सहेजी गईं।',
      demoSectionTitle: 'डेमो डेटा नियंत्रण',
      demoSectionDesc: 'इतिहास और रिपोर्ट से स्थानीय रूप से लोड किए गए डेमो रिकॉर्ड हटाएं।',
    },
    statuses: {
      OK: 'सही (OK)',
      DETECTED: 'पाया गया',
      DEVIATES: 'विचलित',
      MISSING: 'अनुपस्थित',
      'NOT MEASURED': 'मापा नहीं गया',
      UNKNOWN: 'अज्ञात (UNKNOWN)',
    },
    verdicts: {
      PASS: 'PASS',
      REJECT: 'REJECT',
      NEEDS_REVIEW: 'NEEDS REVIEW',
      DETECTION_ONLY: 'DETECTION ONLY',
      NOT_EVALUATED: 'NOT EVALUATED',
    },
  },
};
