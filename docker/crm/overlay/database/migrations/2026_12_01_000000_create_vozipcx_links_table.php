<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        // Relación entre registros de VozipCX (contactos, llamadas/chats) y del CRM
        Schema::create('vozipcx_links', function (Blueprint $table) {
            $table->id();
            $table->string('kind', 20);
            $table->string('vozipcx_id', 100);
            $table->unsignedBigInteger('crm_id');
            $table->timestamps();
            $table->unique(['kind', 'vozipcx_id']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('vozipcx_links');
    }
};
