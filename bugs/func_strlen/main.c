#include <stdio.h>

int my_strlen(const char *s)
{
    int n = 0;
    while (s[n+1] != '\0')
        n++;
    return n;
}

int main(void)
{
    printf("%d\n", my_strlen("hello"));
    return 0;
}
