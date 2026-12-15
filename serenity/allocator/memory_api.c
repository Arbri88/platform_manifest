/* Android ARM64 compatibility probe. Only uses this process's own anonymous page. */
#include <errno.h>
#include <stdio.h>
#include <sys/mman.h>
#include <unistd.h>
#ifndef MADV_DONTNEED_LOCKED
#define MADV_DONTNEED_LOCKED 24
#endif
int main(void) {
    if (getuid()!=2000 || geteuid()!=2000 || getpagesize()!=4096) return 10;
    volatile unsigned char* page=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    if (page==MAP_FAILED) return 11;
    page[0]=33;
    if (madvise((void*)page,4096,MADV_DONTNEED)!=0 || page[0]!=0) return 12;
    page[0]=35;
    errno=0;
    int rc=madvise((void*)page,4096,MADV_DONTNEED_LOCKED);
    int error=errno;
    int first=page[0];
    if (munmap((void*)page,4096)!=0) return 13;
    printf("{\"ordinary_discard\":true,\"page_bytes\":4096,\"advice\":%d,\"rc\":%d,\"errno\":%d,\"value_after\":%d}\n",
           MADV_DONTNEED_LOCKED,rc,error,first);
    if (rc==0 && first==0) return 0;
    if (rc==-1 && error==EINVAL && first==35) return 2;
    return 3;
}
