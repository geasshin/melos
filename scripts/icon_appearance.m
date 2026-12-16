// Rend l’icône d’un .app telle que macOS la dessine dans une apparence donnée (claire, sombre),
// avec le moteur d’icônes du système (IconServices, framework privé). Sert à voir, avant de publier,
// ce que le traitement automatique « icônes sombres » fait d’une icône qui n’a pas de variante sombre :
// c’est ce traitement qui rend l’icône de Melos noire sur noir (docs/design/icone-sombre/).
//
// Outil de QA local, jamais embarqué dans l’app. Utilisé par scripts/icon_appearance.sh.
//
//   clang -fobjc-arc -framework Foundation -framework CoreGraphics -framework ImageIO \
//     scripts/icon_appearance.m -o <scratch>/icon_appearance
//   <scratch>/icon_appearance <bundle.app> <sortie.png> <apparence : 0 claire, 1 sombre> [taille]
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <ImageIO/ImageIO.h>
#import <objc/runtime.h>
#import <objc/message.h>
#include <dlfcn.h>

int main(int argc, char **argv) {
  if (argc < 4) { fprintf(stderr, "usage: %s <bundle.app> <sortie.png> <0|1> [taille]\n", argv[0]); return 64; }
  if (!dlopen("/System/Library/PrivateFrameworks/IconServices.framework/IconServices", RTLD_NOW)) { fprintf(stderr, "IconServices introuvable\n"); return 2; }
  double size = argc > 4 ? atof(argv[4]) : 512;
  NSURL *url = [NSURL fileURLWithPath:@(argv[1])];
  id icon = ((id(*)(id, SEL, id))objc_msgSend)([objc_getClass("ISIcon") alloc], sel_registerName("initWithURL:"), url);
  id desc = ((id(*)(id, SEL, CGSize, double))objc_msgSend)([objc_getClass("ISImageDescriptor") alloc],
              sel_registerName("initWithSize:scale:"), CGSizeMake(size, size), 1.0);
  ((void(*)(id, SEL, long))objc_msgSend)(desc, sel_registerName("setAppearance:"), atol(argv[3]));
  ((void(*)(id, SEL, BOOL))objc_msgSend)(desc, sel_registerName("setIgnoreCache:"), YES);
  // prepareImageForDescriptor: calcule l’image de façon synchrone ; imageForDescriptor: rendrait un gabarit d’attente.
  id image = ((id(*)(id, SEL, id))objc_msgSend)(icon, sel_registerName("prepareImageForDescriptor:"), desc);
  CGImageRef cg = image ? ((CGImageRef(*)(id, SEL))objc_msgSend)(image, sel_registerName("CGImage")) : NULL;
  if (!cg) { fprintf(stderr, "aucune image rendue\n"); return 3; }
  CGImageDestinationRef out = CGImageDestinationCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:@(argv[2])],
                                                              CFSTR("public.png"), 1, NULL);
  CGImageDestinationAddImage(out, cg, NULL);
  return CGImageDestinationFinalize(out) ? 0 : 4;
}
