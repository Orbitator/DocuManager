// DocuManager als eigenes Programmfenster (ohne Browser): WebKit-Ansicht auf den lokalen Dienst 127.0.0.1:8765.
// Gebaut bei der Installation mit:
//   clang -fobjc-arc -O2 -mmacosx-version-min=14.0 -framework Cocoa -framework WebKit fenster.m -o DocuManagerFenster
// Das Programm liegt in DocuManager.app/Contents/MacOS und erscheint daher mit Name und Symbol von DocuManager im Dock.
//
// Was ein Browser von selbst kann und hier nachgebildet wird:
//  - Drucken (window.print) über den macOS-Druckdialog, auch in Fenstern, die die Seite selbst öffnet (Brief drucken)
//  - Herunterladen (ZIP-Export, Sicherung, ChatGPT-Paket) in den Ordner „Downloads“, danach im Finder zeigen
//  - Dateiauswahl (<input type=file>), Hinweise/Rückfragen (alert, confirm, prompt)
//  - Links nach außen (z. B. gesetze-im-internet.de, chatgpt.com, mailto:) öffnen im Standardbrowser bzw. in Mail
//  - Menüs mit Kopieren/Einfügen, Neu laden, Zoom; Beenden stoppt auch den lokalen Dienst
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
#import <PDFKit/PDFKit.h>

static NSString *kStart = @"http://127.0.0.1:8765/";  // mit Argument: Adresse des NAS (z. B. http://192.168.178.20:8765/)

@interface Fenster : NSObject <NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate,
                               WKScriptMessageHandler, WKDownloadDelegate>
@property(strong) NSWindow *haupt;
@property(strong) WKWebView *web;
@property(strong) NSMutableArray<NSWindow *> *neben;
@property(strong) NSMapTable<WKDownload *, NSURL *> *ziele;
@property(strong) WKWebViewConfiguration *konfig;
@property NSInteger versuche;
@end

// DIN A4 erzwingen: das A4-Papier des gewählten Druckers suchen und als Seitenformat setzen.
// Nur einen Papiernamen vorzugeben genügt nicht immer – manche Treiber nennen A4 anders und fallen
// dann auf ihr Standardpapier (US-Letter/Legal) zurück, was der Drucker als falsches Format meldet.
static void setzeA4(NSPrintInfo *info) {
  info.paperName = @"iso-a4";
  info.paperSize = NSMakeSize(595.276, 841.89);   // 210 × 297 mm in Punkt
  info.orientation = NSPaperOrientationPortrait;
  PMPrinter drucker = NULL;
  if (PMSessionGetCurrentPrinter((PMPrintSession)info.PMPrintSession, &drucker) != noErr || !drucker) return;
  CFArrayRef papiere = NULL;  // gehört dem Drucker, nicht freigeben
  if (PMPrinterGetPaperList(drucker, &papiere) != noErr || !papiere) return;
  for (CFIndex i = 0; i < CFArrayGetCount(papiere); i++) {
    PMPaper papier = (PMPaper)CFArrayGetValueAtIndex(papiere, i);
    double b = 0, h = 0;
    PMPaperGetWidth(papier, &b);
    PMPaperGetHeight(papier, &h);
    if (fabs(b - 595.276) > 3 || fabs(h - 841.89) > 3) continue;
    PMPageFormat format = NULL;
    if (PMCreatePageFormatWithPMPaper(&format, papier) == noErr && format) {
      PMCopyPageFormat(format, (PMPageFormat)info.PMPageFormat);
      [info updateFromPMPageFormat];
      PMRelease(format);
    }
    break;
  }
}

@implementation Fenster

- (BOOL)intern:(NSURL *)u {
  NSString *startHost = [NSURL URLWithString:kStart].host;
  return [u.host isEqualToString:@"127.0.0.1"] || [u.host isEqualToString:@"localhost"] ||
         (startHost.length && [u.host isEqualToString:startHost]);
}
- (BOOL)lokal {
  NSString *h = [NSURL URLWithString:kStart].host;
  return [h isEqualToString:@"127.0.0.1"] || [h isEqualToString:@"localhost"];
}

- (WKWebView *)ansichtMit:(WKWebViewConfiguration *)k {
  WKWebView *w = [[WKWebView alloc] initWithFrame:NSMakeRect(0, 0, 1280, 860) configuration:k];
  w.navigationDelegate = self;
  w.UIDelegate = self;
  w.allowsBackForwardNavigationGestures = NO;  // kein versehentliches Zurückblättern per Wischgeste
  w.allowsMagnification = YES;
  w.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
  return w;
}

- (NSWindow *)fensterFuer:(WKWebView *)w titel:(NSString *)titel breite:(CGFloat)b hoehe:(CGFloat)h {
  NSWindow *f = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, b, h)
                                            styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable |
                                                      NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
                                              backing:NSBackingStoreBuffered
                                                defer:NO];
  f.title = titel;
  f.releasedWhenClosed = NO;
  f.contentView = w;
  f.delegate = self;
  f.minSize = NSMakeSize(720, 480);
  return f;
}

- (void)menue {
  NSMenu *leiste = [NSMenu new];
  NSMenuItem *appEintrag = [NSMenuItem new];
  [leiste addItem:appEintrag];
  NSMenu *app = [[NSMenu alloc] initWithTitle:@"DocuManager"];
  [app addItemWithTitle:@"DocuManager ausblenden" action:@selector(hide:) keyEquivalent:@"h"];
  [app addItem:NSMenuItem.separatorItem];
  [app addItemWithTitle:@"DocuManager beenden" action:@selector(terminate:) keyEquivalent:@"q"];
  appEintrag.submenu = app;

  NSMenuItem *bearbEintrag = [NSMenuItem new];
  [leiste addItem:bearbEintrag];
  NSMenu *bearb = [[NSMenu alloc] initWithTitle:@"Bearbeiten"];
  [bearb addItemWithTitle:@"Widerrufen" action:@selector(undo:) keyEquivalent:@"z"];
  NSMenuItem *wieder = [bearb addItemWithTitle:@"Wiederholen" action:@selector(redo:) keyEquivalent:@"z"];
  wieder.keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagShift;
  [bearb addItem:NSMenuItem.separatorItem];
  [bearb addItemWithTitle:@"Ausschneiden" action:@selector(cut:) keyEquivalent:@"x"];
  [bearb addItemWithTitle:@"Kopieren" action:@selector(copy:) keyEquivalent:@"c"];
  [bearb addItemWithTitle:@"Einsetzen" action:@selector(paste:) keyEquivalent:@"v"];
  [bearb addItemWithTitle:@"Alles auswählen" action:@selector(selectAll:) keyEquivalent:@"a"];
  bearbEintrag.submenu = bearb;

  NSMenuItem *ansichtEintrag = [NSMenuItem new];
  [leiste addItem:ansichtEintrag];
  NSMenu *ansicht = [[NSMenu alloc] initWithTitle:@"Darstellung"];
  [ansicht addItemWithTitle:@"Neu laden" action:@selector(neuLaden:) keyEquivalent:@"r"];
  [ansicht addItem:NSMenuItem.separatorItem];
  [ansicht addItemWithTitle:@"Vergrößern" action:@selector(groesser:) keyEquivalent:@"+"];
  [ansicht addItemWithTitle:@"Verkleinern" action:@selector(kleiner:) keyEquivalent:@"-"];
  [ansicht addItemWithTitle:@"Originalgröße" action:@selector(original:) keyEquivalent:@"0"];
  ansichtEintrag.submenu = ansicht;

  NSMenuItem *fensterEintrag = [NSMenuItem new];
  [leiste addItem:fensterEintrag];
  NSMenu *fenster = [[NSMenu alloc] initWithTitle:@"Fenster"];
  [fenster addItemWithTitle:@"Im Dock ablegen" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
  [fenster addItemWithTitle:@"Zoomen" action:@selector(performZoom:) keyEquivalent:@""];
  [fenster addItemWithTitle:@"Schließen" action:@selector(performClose:) keyEquivalent:@"w"];
  fensterEintrag.submenu = fenster;
  NSApp.windowsMenu = fenster;
  NSApp.mainMenu = leiste;
}

- (WKWebView *)aktiveAnsicht {
  NSView *v = NSApp.keyWindow.contentView;
  return [v isKindOfClass:WKWebView.class] ? (WKWebView *)v : self.web;
}
- (void)neuLaden:(id)s { [[self aktiveAnsicht] reload]; }
- (void)groesser:(id)s { WKWebView *w = [self aktiveAnsicht]; w.pageZoom = MIN(w.pageZoom + 0.1, 3.0); }
- (void)kleiner:(id)s { WKWebView *w = [self aktiveAnsicht]; w.pageZoom = MAX(w.pageZoom - 0.1, 0.5); }
- (void)original:(id)s { [self aktiveAnsicht].pageZoom = 1.0; }

- (void)applicationDidFinishLaunching:(NSNotification *)n {
  setzeA4(NSPrintInfo.sharedPrintInfo);  // auch Standard-Druckformat dieses Programms: DIN A4
  self.neben = [NSMutableArray new];
  self.ziele = [NSMapTable weakToStrongObjectsMapTable];
  [self menue];
  WKWebViewConfiguration *k = [WKWebViewConfiguration new];
  WKUserContentController *u = [WKUserContentController new];
  [u addScriptMessageHandler:self name:@"drucken"];
  [u addScriptMessageHandler:self name:@"beenden"];
  [u addScriptMessageHandler:self name:@"pdfdrucken"];
  NSString *js = @"window.print = function () { window.webkit.messageHandlers.drucken.postMessage(1); };"
                  "window.documanagerFenster = true;"
                  // Rücklöschtaste (⌫) blättert nie zurück – auch nicht in Briefvorschau, PDF-Ansicht oder Druckfenster
                  "document.addEventListener('keydown', function (e) {"
                  "  if (e.key !== 'Backspace') return;"
                  "  var t = e.target, feld = t && (t.isContentEditable || /^(TEXTAREA|SELECT)$/.test(t.tagName) ||"
                  "    (t.tagName === 'INPUT' && !/^(checkbox|radio|button|submit|reset|file|image|range|color)$/.test(t.type)));"
                  "  if (!feld) e.preventDefault();"
                  "}, true);";
  [u addUserScript:[[WKUserScript alloc] initWithSource:js
                                          injectionTime:WKUserScriptInjectionTimeAtDocumentStart
                                       forMainFrameOnly:NO]];
  k.userContentController = u;
  k.preferences.javaScriptCanOpenWindowsAutomatically = YES;
  @try { [k.preferences setValue:@NO forKey:@"backspaceKeyNavigationEnabled"]; } @catch (NSException *x) {}
  self.konfig = k;
  self.web = [self ansichtMit:k];
  self.haupt = [self fensterFuer:self.web titel:@"DocuManager" breite:1360 hoehe:880];
  [self.haupt center];
  [self.haupt setFrameAutosaveName:@"DocuManagerHauptfenster"];
  [self.haupt makeKeyAndOrderFront:nil];
  [self.web loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:kStart]]];
  [NSApp activate];
}

- (BOOL)applicationShouldHandleReopen:(NSApplication *)a hasVisibleWindows:(BOOL)sichtbar {
  if (!sichtbar) [self.haupt makeKeyAndOrderFront:nil];
  return YES;
}

- (void)windowWillClose:(NSNotification *)n {
  NSWindow *f = n.object;
  if (f == self.haupt) {
    [NSApp terminate:nil];
  } else {
    [self.neben removeObject:f];
  }
}

// Beim Beenden auch den lokalen Dienst stoppen (wie „Beenden“ in der Anwendung)
- (void)applicationWillTerminate:(NSNotification *)n {
  if (![self lokal]) return;  // Den Dienst auf dem NAS nicht beenden
  NSMutableURLRequest *r = [NSMutableURLRequest requestWithURL:[NSURL URLWithString:@"http://127.0.0.1:8765/api/beenden"]];
  r.HTTPMethod = @"POST";
  r.timeoutInterval = 2;
  [r setValue:@"lokal" forHTTPHeaderField:@"X-Korrespondenz"];
  [r setValue:@"application/json" forHTTPHeaderField:@"Content-Type"];
  r.HTTPBody = [@"{}" dataUsingEncoding:NSUTF8StringEncoding];
  dispatch_semaphore_t fertig = dispatch_semaphore_create(0);
  [[[NSURLSession sharedSession] dataTaskWithRequest:r
                                   completionHandler:^(NSData *d, NSURLResponse *x, NSError *e) {
                                     dispatch_semaphore_signal(fertig);
                                   }] resume];
  dispatch_semaphore_wait(fertig, dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC));
}

// --- Navigation: Interne Seiten hier, alles andere im Standardprogramm ---------------------------------------
- (void)webView:(WKWebView *)w decidePolicyForNavigationAction:(WKNavigationAction *)a
    decisionHandler:(void (^)(WKNavigationActionPolicy))h {
  NSURL *u = a.request.URL;
  if (a.navigationType == WKNavigationTypeBackForward) { h(WKNavigationActionPolicyCancel); return; }  // nie zurückblättern
  if (a.shouldPerformDownload) { h(WKNavigationActionPolicyDownload); return; }
  if ([self intern:u] || [u.scheme isEqualToString:@"about"] || [u.scheme isEqualToString:@"blob"] ||
      [u.scheme isEqualToString:@"data"]) {
    h(WKNavigationActionPolicyAllow);
    return;
  }
  [[NSWorkspace sharedWorkspace] openURL:u];  // http(s) nach außen, mailto: …
  h(WKNavigationActionPolicyCancel);
}

- (void)webView:(WKWebView *)w decidePolicyForNavigationResponse:(WKNavigationResponse *)r
    decisionHandler:(void (^)(WKNavigationResponsePolicy))h {
  NSString *anhang = nil;
  if ([r.response isKindOfClass:NSHTTPURLResponse.class])
    anhang = [(NSHTTPURLResponse *)r.response valueForHTTPHeaderField:@"Content-Disposition"];
  if ((anhang && [anhang.lowercaseString hasPrefix:@"attachment"]) || !r.canShowMIMEType) {
    h(WKNavigationResponsePolicyDownload);
    return;
  }
  h(WKNavigationResponsePolicyAllow);
}

- (void)webView:(WKWebView *)w didFinishNavigation:(WKNavigation *)n {
  self.versuche = 0;
  if (w == self.web) return;  // Hauptfenster heißt immer „DocuManager“
  if (w.title.length) w.window.title = w.title;
}

// Dienst startet noch: kurz warten und erneut laden
- (void)webView:(WKWebView *)w didFailProvisionalNavigation:(WKNavigation *)n withError:(NSError *)e {
  if (w != self.web || self.versuche++ > 30) return;
  dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
    [self.web loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:kStart]]];
  });
}

// --- Herunterladen in „Downloads“ -------------------------------------------------------------------------
- (void)webView:(WKWebView *)w navigationAction:(WKNavigationAction *)a didBecomeDownload:(WKDownload *)d {
  d.delegate = self;
}
- (void)webView:(WKWebView *)w navigationResponse:(WKNavigationResponse *)r didBecomeDownload:(WKDownload *)d {
  d.delegate = self;
}
- (void)download:(WKDownload *)d decideDestinationUsingResponse:(NSURLResponse *)antwort
    suggestedFilename:(NSString *)name completionHandler:(void (^)(NSURL *))h {
  NSFileManager *fm = NSFileManager.defaultManager;
  NSURL *ordner = [fm URLsForDirectory:NSDownloadsDirectory inDomains:NSUserDomainMask].firstObject;
  if (!name.length) name = @"Download";
  NSURL *ziel = [ordner URLByAppendingPathComponent:name];
  for (int i = 2; [fm fileExistsAtPath:ziel.path]; i++) {
    NSString *basis = name.stringByDeletingPathExtension, *endung = name.pathExtension;
    NSString *neu = endung.length ? [NSString stringWithFormat:@"%@ %d.%@", basis, i, endung]
                                  : [NSString stringWithFormat:@"%@ %d", basis, i];
    ziel = [ordner URLByAppendingPathComponent:neu];
  }
  [self.ziele setObject:ziel forKey:d];
  h(ziel);
}
- (void)downloadDidFinish:(WKDownload *)d {
  NSURL *ziel = [self.ziele objectForKey:d];
  if (ziel) [[NSWorkspace sharedWorkspace] activateFileViewerSelectingURLs:@[ ziel ]];
  [self leeresFensterSchliessen:d.webView];
}
- (void)download:(WKDownload *)d didFailWithError:(NSError *)e resumeData:(NSData *)r {
  NSAlert *x = [NSAlert new];
  x.messageText = @"Herunterladen fehlgeschlagen";
  x.informativeText = e.localizedDescription;
  [x runModal];
  [self leeresFensterSchliessen:d.webView];
}
// Ein eigens für einen Download geöffnetes Fenster bleibt sonst leer stehen
- (void)leeresFensterSchliessen:(WKWebView *)w {
  if (w && w != self.web && (!w.URL || [w.URL.absoluteString isEqualToString:@"about:blank"])) [w.window close];
}

// --- Neue Fenster (window.open, target=_blank) ---------------------------------------------------------------
- (WKWebView *)webView:(WKWebView *)w createWebViewWithConfiguration:(WKWebViewConfiguration *)k
       forNavigationAction:(WKNavigationAction *)a windowFeatures:(WKWindowFeatures *)f {
  NSURL *u = a.request.URL;
  if (u.absoluteString.length && ![u.absoluteString isEqualToString:@"about:blank"] && ![self intern:u]) {
    [[NSWorkspace sharedWorkspace] openURL:u];
    return nil;
  }
  WKWebView *neu = [self ansichtMit:k];
  NSWindow *fen = [self fensterFuer:neu titel:@"DocuManager" breite:960 hoehe:900];
  [self.neben addObject:fen];
  [fen cascadeTopLeftFromPoint:NSMakePoint(NSMinX(w.window.frame) + 40, NSMaxY(w.window.frame) - 40)];
  [fen makeKeyAndOrderFront:nil];
  return neu;
}
- (void)webViewDidClose:(WKWebView *)w {
  if (w != self.web) [w.window close];
}

// --- Hinweise, Rückfragen, Eingaben, Dateiauswahl ----------------------------------------------------------
- (void)zeige:(NSAlert *)x imFenster:(WKWebView *)w fertig:(void (^)(NSModalResponse))h {
  if (w.window) [x beginSheetModalForWindow:w.window completionHandler:h];
  else h([x runModal]);
}
- (void)webView:(WKWebView *)w runJavaScriptAlertPanelWithMessage:(NSString *)m
    initiatedByFrame:(WKFrameInfo *)f completionHandler:(void (^)(void))h {
  NSAlert *x = [NSAlert new];
  x.messageText = m;
  [x addButtonWithTitle:@"OK"];
  [self zeige:x imFenster:w fertig:^(NSModalResponse r) { h(); }];
}
- (void)webView:(WKWebView *)w runJavaScriptConfirmPanelWithMessage:(NSString *)m
    initiatedByFrame:(WKFrameInfo *)f completionHandler:(void (^)(BOOL))h {
  NSAlert *x = [NSAlert new];
  x.messageText = m;
  [x addButtonWithTitle:@"OK"];
  [x addButtonWithTitle:@"Abbrechen"];
  [self zeige:x imFenster:w fertig:^(NSModalResponse r) { h(r == NSAlertFirstButtonReturn); }];
}
- (void)webView:(WKWebView *)w runJavaScriptTextInputPanelWithPrompt:(NSString *)m defaultText:(NSString *)vorgabe
    initiatedByFrame:(WKFrameInfo *)f completionHandler:(void (^)(NSString *))h {
  NSAlert *x = [NSAlert new];
  x.messageText = m;
  [x addButtonWithTitle:@"OK"];
  [x addButtonWithTitle:@"Abbrechen"];
  NSTextField *feld = [[NSTextField alloc] initWithFrame:NSMakeRect(0, 0, 320, 24)];
  feld.stringValue = vorgabe ?: @"";
  x.accessoryView = feld;
  x.window.initialFirstResponder = feld;
  [self zeige:x imFenster:w fertig:^(NSModalResponse r) { h(r == NSAlertFirstButtonReturn ? feld.stringValue : nil); }];
}
- (void)webView:(WKWebView *)w runOpenPanelWithParameters:(WKOpenPanelParameters *)p
    initiatedByFrame:(WKFrameInfo *)f completionHandler:(void (^)(NSArray<NSURL *> *))h {
  NSOpenPanel *o = [NSOpenPanel openPanel];
  o.allowsMultipleSelection = p.allowsMultipleSelection;
  o.canChooseDirectories = p.allowsDirectories;
  o.canChooseFiles = YES;
  if (w.window) {
    [o beginSheetModalForWindow:w.window completionHandler:^(NSModalResponse r) { h(r == NSModalResponseOK ? o.URLs : nil); }];
  } else {
    h([o runModal] == NSModalResponseOK ? o.URLs : nil);
  }
}

// --- Drucken und Beenden aus der Seite -----------------------------------------------------------------------
- (void)userContentController:(WKUserContentController *)u didReceiveScriptMessage:(WKScriptMessage *)m {
  if ([m.name isEqualToString:@"beenden"]) {
    [NSApp terminate:nil];
    return;
  }
  WKWebView *w = m.webView;
  if ([m.name isEqualToString:@"pdfdrucken"] && [m.body isKindOfClass:NSDictionary.class]) {
    // Dokument (PDF/Bild, im Programm schon auf A4 gebracht) wie aus der Vorschau-App drucken
    NSDictionary *b = m.body;
    NSData *daten = [[NSData alloc] initWithBase64EncodedString:[b[@"pdf"] description] options:0];
    PDFDocument *pdf = daten ? [[PDFDocument alloc] initWithData:daten] : nil;
    if (pdf.pageCount) [self pdfDrucken:pdf titel:[b[@"titel"] description] fenster:w.window einpassen:YES];
    return;
  }
  if (![m.name isEqualToString:@"drucken"] || !w) return;
  if (!w.window) { [self direktDrucken:w]; return; }
  // Drucken wie aus der Vorschau-App: erst eine A4-PDF erzeugen (ohne Dialog), dann diese PDF über PDFKit drucken.
  // Der direkte Druck der Webansicht schickte randlose bzw. eigene Seitenmaße, die der Drucker als falsches
  // Papierformat meldete; eine PDF druckt macOS mit dem normalen A4-Papier des Druckers.
  NSURL *ziel = [NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:
                  [NSString stringWithFormat:@"DocuManager-Druck-%@.pdf", NSUUID.UUID.UUIDString]]];
  NSPrintInfo *info = [self seitenFormat];
  info.jobDisposition = NSPrintSaveJob;
  info.dictionary[NSPrintJobSavingURL] = ziel;
  NSPrintOperation *op = [w printOperationWithPrintInfo:info];
  op.showsPrintPanel = NO;
  op.showsProgressPanel = NO;
  op.view.frame = w.bounds;
  NSDictionary *auftrag = @{@"ziel": ziel, @"ansicht": w};
  [op runOperationModalForWindow:w.window delegate:self didRunSelector:@selector(pdfFertig:erfolg:kontext:)
                     contextInfo:(__bridge_retained void *)auftrag];
}

// A4, ohne Seitenränder (die Ränder setzt die Briefseite per @page), eine Seite breit
- (NSPrintInfo *)seitenFormat {
  NSPrintInfo *info = [NSPrintInfo.sharedPrintInfo copy];
  setzeA4(info);
  info.topMargin = info.bottomMargin = info.leftMargin = info.rightMargin = 0;
  info.horizontalPagination = NSPrintingPaginationModeFit;
  info.verticalPagination = NSPrintingPaginationModeAutomatic;
  info.horizontallyCentered = NO;
  info.verticallyCentered = NO;
  return info;
}

- (void)pdfFertig:(NSPrintOperation *)op erfolg:(BOOL)ok kontext:(void *)k {
  NSDictionary *auftrag = (__bridge_transfer NSDictionary *)k;
  NSURL *ziel = auftrag[@"ziel"];
  WKWebView *w = auftrag[@"ansicht"];
  NSData *daten = ok ? [NSData dataWithContentsOfURL:ziel] : nil;
  [NSFileManager.defaultManager removeItemAtURL:ziel error:nil];
  PDFDocument *pdf = daten ? [[PDFDocument alloc] initWithData:daten] : nil;
  dispatch_async(dispatch_get_main_queue(), ^{  // erst nach dem Schließen des ersten Vorgangs den Druckdialog zeigen
    if (!pdf || pdf.pageCount == 0) { [self direktDrucken:w]; return; }  // Rückfall: Webansicht direkt drucken
    [self pdfDrucken:pdf titel:(w.title.length ? w.title : @"Brief") fenster:w.window einpassen:NO];
  });
}

// PDF über den macOS-Druckdialog drucken: A4 mit den normalen Rändern des Druckers – wie aus der Vorschau-App.
// `einpassen`: ganzseitige Scans verkleinern, damit am Rand nichts abgeschnitten wird (Briefe bleiben 1:1).
- (void)pdfDrucken:(PDFDocument *)pdf titel:(NSString *)titel fenster:(NSWindow *)fenster einpassen:(BOOL)einpassen {
  NSPrintInfo *info = [NSPrintInfo.sharedPrintInfo copy];
  setzeA4(info);
  NSPrintOperation *druck = [pdf printOperationForPrintInfo:info
                                                scalingMode:(einpassen ? kPDFPrintPageScaleDownToFit : kPDFPrintPageScaleNone)
                                                 autoRotate:YES];
  druck.showsPrintPanel = YES;  // der macOS-Druckdialog
  druck.printPanel.options |= NSPrintPanelShowsPaperSize | NSPrintPanelShowsOrientation | NSPrintPanelShowsPreview;
  druck.showsProgressPanel = YES;
  druck.jobTitle = titel.length ? titel : @"Dokument";
  if (fenster) [druck runOperationModalForWindow:fenster delegate:nil didRunSelector:nil contextInfo:nil];
  else [druck runOperation];
}

// Rückfall (bisheriger Weg): die Webansicht direkt drucken
- (void)direktDrucken:(WKWebView *)w {
  NSPrintOperation *op = [w printOperationWithPrintInfo:[self seitenFormat]];
  op.showsPrintPanel = YES;
  op.printPanel.options |= NSPrintPanelShowsPaperSize | NSPrintPanelShowsOrientation | NSPrintPanelShowsPreview;
  op.showsProgressPanel = YES;
  op.view.frame = w.bounds;
  if (w.window) [op runOperationModalForWindow:w.window delegate:nil didRunSelector:nil contextInfo:nil];
  else [op runOperation];
}

@end

int main(int argc, const char *argv[]) {
  @autoreleasepool {
    NSApplication *app = [NSApplication sharedApplication];
    [app setActivationPolicy:NSApplicationActivationPolicyRegular];
    if (argc > 1 && [[NSString stringWithUTF8String:argv[1]] hasPrefix:@"http"]) {
      kStart = [NSString stringWithUTF8String:argv[1]];
      if (![kStart hasSuffix:@"/"]) kStart = [kStart stringByAppendingString:@"/"];
    }
    static Fenster *fenster;  // NSApplication hält den Delegate nur schwach
    fenster = [Fenster new];
    app.delegate = fenster;
    [app run];
  }
  return 0;
}
