/* opjt REDUCE OUT: decodes with OpenJPEG the files named in standard input, as engine/jpxt does.
   Samples come out in 8 bits, small components repeated and sYCC turned into RGB. */
#include <openjpeg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static char why[256];
static void quiet(const char *m, void *c) { (void)m; (void)c; }
static void keep(const char *m, void *c) {
    (void)c;
    if (why[0]) return;
    strncpy(why, m, sizeof why - 1);
    for (char *p = why; *p; p++) if (*p == ' ' || *p == '\n') *p = '_';
}
static unsigned char byte(long v, int bits, int sign) {
    long most = (1L << bits) - 1;
    if (sign) v += 1L << (bits - 1);
    v = v < 0 ? 0 : v > most ? most : v;
    return bits == 8 ? v : bits > 8 ? v >> (bits - 8) : (v * 255 + most / 2) / most;
}
static unsigned char clip(double v) { return v < 0 ? 0 : v > 255 ? 255 : v + .5; }

static void write_image(opj_image_t *im, int reduce, const char *dir, int k, long ns) {
    long w = 0, h = 0, n = im->numcomps, mx = 99, my = 99;
    int alpha = 0;
    for (long i = 0; i < n; i++) {
        opj_image_comp_t *c = im->comps + i;
        if (c->w > w) w = c->w;
        if (c->h > h) h = c->h;
        if (c->dx < mx) mx = c->dx;
        if (c->dy < my) my = c->dy;
        if (c->alpha) alpha = 1;
        if (!c->data) { printf("error no_samples 0 0 0 0 0 %ld 0\n", ns); return; }
    }
    unsigned char *o = malloc(w * h * n);
    for (long i = 0; i < n; i++) {
        opj_image_comp_t *c = im->comps + i;
        long x0 = reduce ? 0 : im->x0, y0 = reduce ? 0 : im->y0;
        long cx = (x0 + c->dx - 1) / c->dx, cy = (y0 + c->dy - 1) / c->dy;
        for (long y = 0; y < h; y++) for (long x = 0; x < w; x++) {
            long u = mx == 1 ? (x0 + x) / c->dx - cx : x * mx / c->dx, v = my == 1 ? (y0 + y) / c->dy - cy : y * my / c->dy;
            u = u < 0 ? 0 : u >= c->w ? c->w - 1 : u;
            v = v < 0 ? 0 : v >= c->h ? c->h - 1 : v;
            o[(y * w + x) * n + i] = byte(c->data[v * c->w + u], c->prec, c->sgnd);
        }
    }
    if (im->color_space == OPJ_CLRSPC_SYCC && n >= 3) for (unsigned char *p = o; p < o + w * h * n; p += n) {
        double y = p[0], b = p[1] - 128., r = p[2] - 128.;
        p[0] = clip(y + 1.402 * r);
        p[1] = clip(y - .344136 * b - .714136 * r);
        p[2] = clip(y + 1.772 * b);
    }
    printf("ok %ld %ld %ld %d %s %d %ld 0\n", w, h, n, im->color_space, alpha ? "true" : "false", im->comps[0].prec, ns);
    if (strcmp(dir, "-")) {
        char path[1024];
        snprintf(path, sizeof path, "%s/%d.raw", dir, k);
        FILE *f = fopen(path, "wb");
        if (f) { fwrite(o, 1, w * h * n, f); fclose(f); }
    }
    free(o);
}

int main(int argc, char **argv) {
    char path[4096];
    if (argc < 3) return 2;
    for (int k = 0; fgets(path, sizeof path, stdin); k++) {
        path[strcspn(path, "\n")] = 0;
        printf("> %s\n", path);
        why[0] = 0;
        unsigned char head[12] = {0};
        FILE *f = fopen(path, "rb");
        if (f) { fread(head, 1, 12, f); fclose(f); }
        opj_dparameters_t p;
        opj_set_default_decoder_parameters(&p);
        p.cp_reduce = atoi(argv[1]);
        opj_codec_t *c = opj_create_decompress(memcmp(head + 4, "jP  ", 4) ? OPJ_CODEC_J2K : OPJ_CODEC_JP2);
        opj_set_error_handler(c, keep, 0);
        opj_set_warning_handler(c, quiet, 0);
        opj_set_info_handler(c, quiet, 0);
        opj_setup_decoder(c, &p);
        opj_decoder_set_strict_mode(c, 0);
        opj_stream_t *s = opj_stream_create_default_file_stream(path, 1);
        opj_image_t *im = 0;
        struct timespec a, b;
        clock_gettime(CLOCK_MONOTONIC, &a);
        int ok = s && opj_read_header(s, c, &im) && opj_decode(c, s, im);
        clock_gettime(CLOCK_MONOTONIC, &b);
        long ns = (b.tv_sec - a.tv_sec) * 1000000000L + b.tv_nsec - a.tv_nsec;
        if (ok) write_image(im, p.cp_reduce, argv[2], k, ns);
        else printf("error %s 0 0 0 0 0 %ld 0\n", why[0] ? why : "unknown", ns);
        fflush(stdout);
        if (im) opj_image_destroy(im);
        if (s) opj_stream_destroy(s);
        opj_destroy_codec(c);
    }
}
