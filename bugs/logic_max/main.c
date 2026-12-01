#include <stdio.h>

int main(void)
{
    int t[3] = {-7, -3, -9};
    int max = 0;
    for (int i = 1; i < 3; i++)
        if (t[i] > max)
            max = t[i];
    printf("%d\n", max);
    return 0;
}
