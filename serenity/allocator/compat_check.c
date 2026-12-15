/* AArch64 lab program for the prefixed allocator. It does not replace libc malloc. */
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <pthread.h>
#include <sys/mman.h>
#include "h_malloc.h"

#define LOG(s) (void)!write(1,s,sizeof(s)-1)
#define COUNT(x) (sizeof(x)/sizeof(x[0]))
static const size_t sizes[] = {
    1,8,11,16,17,32,47,64,72,96,127,128,129,255,512,999,1024,1536,2048,
    4095,4096,4097,8192,12288,16384,24576,32768,49152,65536,98304,131072,131073,1048576
};

static int exercise(unsigned pass) {
    for (unsigned i=0; i<COUNT(sizes); i++) {
        size_t n=sizes[i];
        unsigned char* p=h_malloc(n);
        if (!p || (uintptr_t)p%16 || h_malloc_usable_size(p)<n) return 11;
        unsigned char value=(unsigned char)(i+pass+1);
        memset(p,value,n);
        unsigned char *next=h_realloc(p,n+31);
        if (!next) return 12;
        for (size_t k=0; k<n; k++) if (next[k]!=value) return 13;
        memset(next,0x35,n+31);
        h_free(next);
        unsigned char *q=h_calloc(n,1);
        if (!q) return 14;
        for (size_t k=0; k<n; k++) if (q[k]!=0) return 15;
        h_free(q);
    }
    for (size_t align=16; align<=4096; align*=2) {
        void *p=NULL;
        if (h_posix_memalign(&p,align,512) || !p || ((uintptr_t)p%align)) return 16;
        memset(p,0x73,512);
        h_free(p);
    }
    return 0;
}
static void *worker(void *arg) {
    return (void *)(uintptr_t)exercise((unsigned)(uintptr_t)arg);
}
int main(void) {
    if (!((getuid()==65534 && getgid()==65534) || (getuid()==2000 && getgid()==2000))) return 18;
    LOG("APP_ALLOCATOR_BEGIN\n");
    if (getpagesize()!=4096) return 19;
    /* Compile and exercise the real h_* entrypoints, including their initialization. */
    int rc=exercise(0);
    if (rc!=0) return rc;
    LOG("APP_ALLOCATOR_BASIC_OK\n");
    pthread_t threads[2];
    for (uintptr_t i=0; i<2; ++i) {
        if (pthread_create(&threads[i],NULL,worker,(void *)(i+1))) return 21;
    }
    for (int i=0; i<2; ++i) {
        void* result=NULL;
        if (pthread_join(threads[i],&result) || result!=NULL) return 22;
    }
    LOG("APP_ALLOCATOR_THREADS_OK\n");
    void* pool[128]={0};
    for (unsigned i=0;i<COUNT(pool);i++) {
        size_t n=16384+(i*271)%32000;
        pool[i]=h_malloc(n);
        if (!pool[i]) return 23;
        memset(pool[i],(int)i,n);
    }
    for (unsigned i=0;i<COUNT(pool);i++) {
        unsigned index=(17*i)%128;
        if (*(unsigned char*)pool[index]!=(unsigned char)index) return 24;
        h_free(pool[index]);
    }
    LOG("APP_ALLOCATOR_128_OK\n");
    return 0;
}
