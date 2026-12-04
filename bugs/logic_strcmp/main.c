#include <stdio.h>
#include <string.h>

int main(void)
{
    char a[] = "epita";
    char b[] = "epita";
    if (a == b)
        printf("same\n");
    else
        printf("different\n");
    return 0;
}
