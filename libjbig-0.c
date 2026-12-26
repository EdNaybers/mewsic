/* libjbig-0.dll: a stand-in written for Mewsic. It is NOT JBIG-KIT (GPL-2.0), and contains nothing of it.
   JBIG-KIT (GPL-2.0) is under a license that does not go together with Mewsic's, so it is left out. This file exists
   only so that the library which names it (libtiff, for TIFF pictures with JBIG compression) can be loaded: every function answers with a refusal. */
#include <stddef.h>
__declspec(dllexport) long long jbg_dec_free(void) { return 0; }
__declspec(dllexport) long long jbg_dec_getimage(void) { return 0; }
__declspec(dllexport) long long jbg_dec_getsize(void) { return 0; }
__declspec(dllexport) long long jbg_dec_in(void) { return 0x40; }
__declspec(dllexport) long long jbg_dec_init(void) { return 0; }
__declspec(dllexport) long long jbg_enc_free(void) { return 0; }
__declspec(dllexport) long long jbg_enc_init(void) { return 0; }
__declspec(dllexport) long long jbg_enc_out(void) { return 0; }
__declspec(dllexport) long long jbg_newlen(void) { return 0; }
__declspec(dllexport) long long jbg_strerror(void) { return (long long)(size_t)"JBIG is not part of Mewsic"; }
