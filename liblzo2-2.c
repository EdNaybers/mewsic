/* liblzo2-2.dll: a stand-in written for Mewsic. It is NOT LZO (GPL-2.0-or-later), and contains nothing of it.
   LZO (GPL-2.0-or-later) is under a license that does not go together with Mewsic's, so it is left out. This file exists
   only so that the library which names it (cairo, for compressed data in cairo scripts) can be loaded: every function answers with a refusal. */
#include <stddef.h>
__declspec(dllexport) long long lzo2a_999_compress(void) { return -1; }
__declspec(dllexport) long long lzo2a_decompress(void) { return -1; }
