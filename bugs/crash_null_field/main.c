#include <stdio.h>
#include <string.h>

struct user
{
    char *name;
    int age;
};

int main(void)
{
    struct user u = {NULL, 30};
    printf("%zu\n", strlen(u.name));
    return 0;
}
