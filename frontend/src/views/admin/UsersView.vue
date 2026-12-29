<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import AdminPage from '@/components/admin/AdminPage.vue'
import AuditPanel from '@/components/admin/AuditPanel.vue'
import CredentialsPanel from '@/components/admin/CredentialsPanel.vue'
import PluginApiTokensPanel from '@/components/admin/PluginApiTokensPanel.vue'
import RateLimitLocksPanel from '@/components/admin/RateLimitLocksPanel.vue'
import UsersPanel from '@/components/admin/UsersPanel.vue'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const { t } = useI18n()
const authAction = ref('login.failed')
</script>

<template>
  <AdminPage :title="t('admin.nav.users')">
    <Tabs default-value="users" class="min-w-0">
      <TabsList
        :aria-label="t('admin.nav.users')"
        class="max-w-full shrink-0 justify-start overflow-x-auto overscroll-x-contain"
      >
        <TabsTrigger value="users">{{ t('admin.users.tabs.users') }}</TabsTrigger>
        <TabsTrigger value="dav">{{ t('admin.users.tabs.dav') }}</TabsTrigger>
        <TabsTrigger value="mcp">{{ t('admin.users.tabs.mcp') }}</TabsTrigger>
        <TabsTrigger value="widget">{{ t('admin.users.tabs.widget') }}</TabsTrigger>
        <TabsTrigger value="plugin-api">{{ t('admin.users.tabs.pluginApi') }}</TabsTrigger>
        <TabsTrigger value="auth">{{ t('admin.users.tabs.auth') }}</TabsTrigger>
      </TabsList>
      <TabsContent value="users" class="mt-4">
        <UsersPanel />
      </TabsContent>
      <TabsContent value="dav" class="mt-4">
        <CredentialsPanel kind="dav" />
      </TabsContent>
      <TabsContent value="mcp" class="mt-4">
        <CredentialsPanel kind="mcp" />
      </TabsContent>
      <TabsContent value="widget" class="mt-4">
        <CredentialsPanel kind="widget" />
      </TabsContent>
      <TabsContent value="plugin-api" class="mt-4">
        <PluginApiTokensPanel />
      </TabsContent>
      <TabsContent value="auth" class="mt-4">
        <div class="flex flex-col gap-6">
          <RateLimitLocksPanel />
          <section>
            <h2 class="text-content text-base font-medium">{{ t('admin.audit.authHistory') }}</h2>
            <div class="mt-3 mb-3 flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                :variant="authAction === 'login.failed' ? 'secondary' : 'outline'"
                @click="authAction = 'login.failed'"
              >
                {{ t('admin.audit.loginFailed') }}
              </Button>
              <Button
                type="button"
                size="sm"
                :variant="authAction === 'auth.rate_limited' ? 'secondary' : 'outline'"
                @click="authAction = 'auth.rate_limited'"
              >
                {{ t('admin.audit.rateLimited') }}
              </Button>
            </div>
            <AuditPanel :action="authAction" :empty-description="t('admin.audit.authEmpty')" />
          </section>
        </div>
      </TabsContent>
    </Tabs>
  </AdminPage>
</template>
