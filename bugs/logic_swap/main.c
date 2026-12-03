#include <stdio.h>

void swap(int *a, int *b)
{
    int tmp = *a;
    *a = *b;
    *b = *a;
}

int main(void)
{
    int x = 1;
    int y = 2;
    swap(&x, &y);
    printf("%d %d\n", x, y);
    return 0;
}
