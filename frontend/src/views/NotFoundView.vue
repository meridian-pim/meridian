<template>
  <div class="bg-surface flex h-dvh flex-col items-center justify-center gap-4">
    <p class="text-content-muted text-sm">页面不存在</p>
    <RouterLink :to="{ name: 'app-overview' }" class="text-brand text-sm hover:underline">
      返回 Meridian
    </RouterLink>
  </div>
</template>
