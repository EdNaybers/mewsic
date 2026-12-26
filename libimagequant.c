/* libimagequant.dll: a stand-in written for Mewsic. It is NOT libimagequant (GPL-3.0-or-later), and contains nothing of it.
   libimagequant (GPL-3.0-or-later) is under a license that does not go together with Mewsic's, so it is left out. This file exists
   only so that the library which names it (Pillow, for one way of reducing a picture to few colors) can be loaded: every function answers with a refusal. */
#include <stddef.h>
__declspec(dllexport) long long liq_attr_create(void) { return 0; }
__declspec(dllexport) long long liq_attr_destroy(void) { return 0; }
__declspec(dllexport) long long liq_get_palette(void) { return 0; }
__declspec(dllexport) long long liq_image_create_rgba(void) { return 0; }
__declspec(dllexport) long long liq_image_destroy(void) { return 0; }
__declspec(dllexport) long long liq_quantize_image(void) { return 0; }
__declspec(dllexport) long long liq_result_destroy(void) { return 0; }
__declspec(dllexport) long long liq_set_dithering_level(void) { return 0; }
__declspec(dllexport) long long liq_set_max_colors(void) { return 0; }
__declspec(dllexport) long long liq_set_output_gamma(void) { return 0; }
__declspec(dllexport) long long liq_version(void) { return 0; }
__declspec(dllexport) long long liq_write_remapped_image_rows(void) { return 0; }
