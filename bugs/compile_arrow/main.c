#include <stdio.h>
#include <stdlib.h>

struct node
{
    int value;
};

int main(void)
{
    struct node *n = malloc(sizeof(struct node));
    n.value = 7;
    printf("%d\n", n->value);
    free(n);
    return 0;
}
